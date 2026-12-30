// Copyright 2026 Leon Boussen. All Rights Reserved.
#include "MangoMotionProcess.h"
#include "MangoMotionHome.h"
#include "MangoMotionSetup.h"
#include "Editor.h"
#include "Misc/Guid.h"
#include "Misc/Paths.h"
#if PLATFORM_WINDOWS
#include "Windows/AllowWindowsPlatformTypes.h"
#include <windows.h>
#include "Windows/HideWindowsPlatformTypes.h"
#endif

DEFINE_LOG_CATEGORY(LogMangoMotionTracker);

FString FMangoMotionProcess::NewStopFile()
{
	return FPaths::ConvertRelativePathToFull(FPaths::ProjectIntermediateDir() / FString::Printf(TEXT("MangoMotionStop_%s"), *FGuid::NewGuid().ToString()));
}

bool FMangoMotionProcess::Start(const FString& Args, FString& OutError)
{
	UMangoMotionSetupSubsystem* Setup = GEditor ? GEditor->GetEditorSubsystem<UMangoMotionSetupSubsystem>() : nullptr;
	if (Setup) { Setup->Refresh(); }
	switch (Setup ? Setup->GetState() : EMangoMotionSetupState::Missing)
	{
	case EMangoMotionSetupState::Ready: break;
	case EMangoMotionSetupState::Running: OutError = TEXT("Setup is still running, wait for it"); return false;
	case EMangoMotionSetupState::Outdated: OutError = TEXT("The tracker needs an update for this version of Mango Motion. Open Window > Mango Motion and press Set up."); return false;
	default: OutError = TEXT("The tracker is not installed yet. Open Window > Mango Motion and press Set up."); return false;
	}
	return Run(FMangoMotionHome::Find().Python(), TEXT("-B -u -m mangomotion ") + Args, FMangoMotionHome::TrackerDir(), OutError);
}

bool FMangoMotionProcess::Run(const FString& Program, const FString& Args, const FString& Dir, FString& OutError)
{
	if (IsValid()) { OutError = TEXT("Already running"); return false; }
	Buffer.Reset(); Tail.Reset();
	OutError = TEXT("Could not start the tracker");
	if (!FPlatformProcess::CreatePipe(ReadPipe, WritePipe)) { return false; }
	Handle = FPlatformProcess::CreateProc(*Program, *Args, false, true, true, nullptr, 0, *Dir, WritePipe, nullptr);
	if (!Handle.IsValid()) { Close(); return false; }
	OutError.Reset();
#if PLATFORM_WINDOWS
	// Windows closes the job when the editor goes away for whatever reason, and that ends everything in it.
	JOBOBJECT_EXTENDED_LIMIT_INFORMATION Info = {};
	Info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
	Job = ::CreateJobObjectW(nullptr, nullptr);
	if (!Job || !::SetInformationJobObject(Job, JobObjectExtendedLimitInformation, &Info, sizeof(Info)) || !::AssignProcessToJobObject(Job, Handle.Get()))
	{
		UE_LOG(LogMangoMotionTracker, Warning, TEXT("Could not tie %s to the editor (error %u)"), *Program, ::GetLastError());
	}
#endif
	return true;
}

bool FMangoMotionProcess::Pump(TFunctionRef<void(const FString&)> OnLine, int32& OutCode)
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
			UE_LOG(LogMangoMotionTracker, Verbose, TEXT("%s"), *Line);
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

void FMangoMotionProcess::LogTail() const
{
	for (const FString& Line : Tail) { UE_LOG(LogMangoMotionTracker, Warning, TEXT("  %s"), *Line); }
}

void FMangoMotionProcess::Kill()
{
	if (!IsValid()) { return; }
	FPlatformProcess::TerminateProc(Handle, true);
	Close();
}

void FMangoMotionProcess::Close()
{
	if (Handle.IsValid()) { FPlatformProcess::CloseProc(Handle); Handle.Reset(); }
#if PLATFORM_WINDOWS
	if (Job) { ::CloseHandle(Job); Job = nullptr; }		// also ends what the process started itself
#endif
	FPlatformProcess::ClosePipe(ReadPipe, WritePipe);
	ReadPipe = WritePipe = nullptr;
}
