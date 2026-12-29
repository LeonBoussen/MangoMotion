#include "VidMocapProcess.h"
#include "VidMocapSettings.h"
#include "Misc/Guid.h"
#include "Misc/Paths.h"
#if PLATFORM_WINDOWS
#include "Windows/AllowWindowsPlatformTypes.h"
#include <windows.h>
#include "Windows/HideWindowsPlatformTypes.h"
#endif

DEFINE_LOG_CATEGORY(LogVidMocapTracker);

namespace
{
	/** Windows closes the job when the editor goes away for whatever reason, and that ends everything in it. */
	void TieToEditor(FProcHandle& Handle)
	{
#if PLATFORM_WINDOWS
		static const HANDLE Job = []
		{
			HANDLE J = ::CreateJobObjectW(nullptr, nullptr);
			JOBOBJECT_EXTENDED_LIMIT_INFORMATION Info = {};
			Info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
			if (J) { ::SetInformationJobObject(J, JobObjectExtendedLimitInformation, &Info, sizeof(Info)); }
			return J;
		}();
		if (!Job || !::AssignProcessToJobObject(Job, Handle.Get())) { UE_LOG(LogVidMocapTracker, Warning, TEXT("Could not tie the tracker process to the editor (error %u)"), ::GetLastError()); }
#endif
	}
}

FString FVidMocapProcess::NewStopFile()
{
	return FPaths::ConvertRelativePathToFull(FPaths::ProjectIntermediateDir() / FString::Printf(TEXT("VidMocapStop_%s"), *FGuid::NewGuid().ToString()));
}

bool FVidMocapProcess::Start(const FString& Args, FString& OutError)
{
	if (IsValid()) { OutError = TEXT("Already running"); return false; }
	const FString Dir = UVidMocapSettings::ResolvePath(GetDefault<UVidMocapSettings>()->TrackerDirectory);
	const FString Python = Dir / TEXT(".venv/Scripts/python.exe");
	if (!FPaths::FileExists(Python))
	{
		OutError = FString::Printf(TEXT("The tracker is not installed: %s is missing. Run the installer, or set the folder in Project Settings > Plugins > VidMocap."), *Python);
		return false;
	}
	Buffer.Reset(); Tail.Reset();
	if (!FPlatformProcess::CreatePipe(ReadPipe, WritePipe)) { OutError = TEXT("Could not start the tracker"); return false; }
	Handle = FPlatformProcess::CreateProc(*Python, *(TEXT("-u -m vidmocap ") + Args), false, true, true, nullptr, 0, *Dir, WritePipe, nullptr);
	if (!Handle.IsValid()) { Close(); OutError = TEXT("Could not start the tracker"); return false; }
	TieToEditor(Handle);
	return true;
}

bool FVidMocapProcess::Pump(TFunctionRef<void(const FString&)> OnLine, int32& OutCode)
{
	if (!IsValid()) { OutCode = -1; return false; }
	const bool bAlive = FPlatformProcess::IsProcRunning(Handle);
	TArray<uint8> Chunk;
	while (FPlatformProcess::ReadPipeToArray(ReadPipe, Chunk) && Chunk.Num()) { Buffer.Append(Chunk); }
	if (!bAlive && Buffer.Num()) { Buffer.Add('\n'); }
	TArray<FString> Lines;
	int32 End;
	while (Buffer.Find((uint8)'\n', End))
	{
		const FUTF8ToTCHAR Text((const ANSICHAR*)Buffer.GetData(), End);
		FString Line = FString(Text.Length(), Text.Get()).TrimStartAndEnd();
		Buffer.RemoveAt(0, End + 1);
		if (Line.IsEmpty()) { continue; }
		if (!Line.StartsWith(TEXT("{")))
		{
			UE_LOG(LogVidMocapTracker, Verbose, TEXT("%s"), *Line);
			if (Tail.Num() >= 25) { Tail.RemoveAt(0); }
			Tail.Add(MoveTemp(Line));
		}
		else { Lines.Add(MoveTemp(Line)); }
	}
	if (!bAlive)
	{
		OutCode = -1;
		FPlatformProcess::GetProcReturnCode(Handle, &OutCode);
		Close();
	}
	for (const FString& Line : Lines) { OnLine(Line); }
	return bAlive;
}

void FVidMocapProcess::LogTail() const
{
	for (const FString& Line : Tail) { UE_LOG(LogVidMocapTracker, Warning, TEXT("  %s"), *Line); }
}

void FVidMocapProcess::Kill()
{
	if (!IsValid()) { return; }
	FPlatformProcess::TerminateProc(Handle, true);
	Close();
}

void FVidMocapProcess::Close()
{
	if (Handle.IsValid()) { FPlatformProcess::CloseProc(Handle); Handle.Reset(); }
	FPlatformProcess::ClosePipe(ReadPipe, WritePipe);
	ReadPipe = WritePipe = nullptr;
}
