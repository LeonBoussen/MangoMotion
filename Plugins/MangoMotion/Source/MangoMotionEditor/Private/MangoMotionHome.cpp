// Copyright 2026 Leon Boussen. All Rights Reserved.
#include "MangoMotionHome.h"
#include "MangoMotionProcess.h"
#include "MangoMotionSettings.h"
#include "MangoMotionSetup.h"
#include "HAL/FileManager.h"
#include "HAL/PlatformMisc.h"
#include "Interfaces/IPluginManager.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#if PLATFORM_WINDOWS
#include "Windows/AllowWindowsPlatformTypes.h"
#include <windows.h>
#include <bcrypt.h>
#include "Windows/HideWindowsPlatformTypes.h"
#endif

namespace
{
	const TCHAR* TrackerFolder = TEXT("Content/Python/Tracker");
	constexpr uint64 GigaByte = 1ull << 30;

	FString CleanFolder(const FString& Path)
	{
		FString P = Path.TrimStartAndEnd().TrimQuotes();
		FPaths::NormalizeDirectoryName(P);
		return P;
	}
	FString ReadText(const FString& File)
	{
		FString Text;
		FFileHelper::LoadFileToString(Text, *File, FFileHelper::EHashOptions::None, FILEREAD_Silent);
		return Text;
	}
	/** The same rule as in setup.ps1: a finished or half finished installation, or models that somebody put there beforehand. */
	bool HasOurFiles(const FString& Dir)
	{
		if (FPaths::FileExists(Dir / TEXT("mangomotion-setup.json")) || FPaths::FileExists(Dir / TEXT("ready.json"))) { return true; }
		int32 Models = 0, Others = 0;
		IFileManager::Get().IterateDirectory(*Dir, [&](const TCHAR* Name, bool bDir) { ++(bDir && FPaths::GetCleanFilename(Name) == TEXT("models") ? Models : Others); return Others == 0; });
		return Models == 1 && Others == 0;
	}
	bool IsEmptyFolder(const FString& Dir)
	{
		bool bEmpty = true;
		IFileManager::Get().IterateDirectory(*Dir, [&bEmpty](const TCHAR*, bool) { bEmpty = false; return false; });
		return bEmpty;
	}
}

FString FMangoMotionHome::TrackerDir()
{
	const TSharedPtr<IPlugin> Plugin = IPluginManager::Get().FindPlugin(TEXT("MangoMotion"));
	return Plugin ? FPaths::ConvertRelativePathToFull(Plugin->GetBaseDir() / TrackerFolder) : FString();
}

FMangoMotionHome FMangoMotionHome::Find()
{
	const FString Install = FPlatformMisc::GetEnvironmentVariable(TEXT("LOCALAPPDATA")) / TEXT("MangoMotion/install.json");
	return Find(FPlatformMisc::GetEnvironmentVariable(TEXT("MANGOMOTION_HOME")), GetDefault<UMangoMotionSettings>()->TrackerHome, ReadText(Install));
}

FMangoMotionHome FMangoMotionHome::Find(const FString& Environment, const FString& Setting, const FString& InstallJson)
{
	FMangoMotionHome H;
	const FString Env = CleanFolder(Environment), Set = CleanFolder(Setting);
	if (!Env.IsEmpty()) { H.Dir = Env; H.From = EFrom::Environment; return H; }
	if (!Set.IsEmpty()) { H.Dir = UMangoMotionSettings::ResolvePath(Set); H.From = EFrom::Setting; return H; }
	const TSharedPtr<FJsonObject> Obj = ParseObject(InstallJson);
	if (Obj && Obj->TryGetStringField(TEXT("home"), H.Dir)) { H.Dir = CleanFolder(H.Dir); }
	if (!H.Dir.IsEmpty()) { H.From = EFrom::InstallFile; }
	return H;
}

bool FMangoMotionHome::Fits(const FString& ReadyJson, const FString& LockHash, const FString& GpuLockHash, bool& bOutGpu)
{
	bOutGpu = false;
	const TSharedPtr<FJsonObject> Obj = ParseObject(ReadyJson);
	FString Lock;
	if (!Obj || !Obj->TryGetStringField(TEXT("lock"), Lock)) { return false; }
	Obj->TryGetBoolField(TEXT("gpu"), bOutGpu);
	const FString& Want = bOutGpu ? GpuLockHash : LockHash;
	return !Want.IsEmpty() && Lock.Equals(Want, ESearchCase::IgnoreCase);
}

EMangoMotionSetupState FMangoMotionHome::Check(bool& bOutGpu) const
{
	bOutGpu = false;
	if (Dir.IsEmpty() || !FPaths::FileExists(Python())) { return EMangoMotionSetupState::Missing; }
	const FString Tracker = TrackerDir();
	return Fits(ReadText(Dir / TEXT("ready.json")), Sha256(Tracker / TEXT("requirements.lock")), Sha256(Tracker / TEXT("requirements_gpu.lock")), bOutGpu) ? EMangoMotionSetupState::Ready : EMangoMotionSetupState::Outdated;
}

FString FMangoMotionHome::Sha256(const FString& File)
{
	TArray<uint8> Data;
	uint8 Hash[32] = {};
	if (!FFileHelper::LoadFileToArray(Data, *File, FILEREAD_Silent)) { return FString(); }
#if PLATFORM_WINDOWS
	if (::BCryptHash(BCRYPT_SHA256_ALG_HANDLE, nullptr, 0, Data.GetData(), (ULONG)Data.Num(), Hash, sizeof(Hash)) < 0) { return FString(); }
#endif
	return BytesToHexLower(Hash, sizeof(Hash));
}

uint64 FMangoMotionHome::FreeSpace(const FString& Path)
{
	uint64 Total = 0, Free = 0;
	return Path.Len() > 1 && Path[1] == ':' && FPlatformMisc::GetDiskTotalAndFreeSpace(Path.Left(2) + TEXT("/"), Total, Free) ? Free : 0;
}

FString FMangoMotionHome::Suggest()
{
	FString Best = TEXT("C:/");
	uint64 Most = 0;
#if PLATFORM_WINDOWS
	for (TCHAR L = 'A'; L <= 'Z'; ++L)
	{
		const FString Drive = FString::Printf(TEXT("%c:/"), L);
		if (::GetDriveTypeW(*Drive.Replace(TEXT("/"), TEXT("\\"))) != DRIVE_FIXED) { continue; }
		const uint64 Free = FreeSpace(Drive);
		if (Free > Most) { Most = Free; Best = Drive; }
	}
#endif
	return Tidy(Best);
}

FString FMangoMotionHome::Tidy(const FString& Picked)
{
	const FString P = CleanFolder(Picked);
	const bool bDrive = P.Len() <= 3 && P.EndsWith(TEXT(":"));
	if (P.IsEmpty() || (!bDrive && !P.EndsWith(TEXT("/")) && (HasOurFiles(P) || IsEmptyFolder(P)))) { return P; }
	return P / TEXT("MangoMotion");
}

FString FMangoMotionHome::WhyNotPath(const FString& Path)
{
	const FString P = CleanFolder(Path);
	if (P.Len() < 4 || !FChar::IsAlpha(P[0]) || P[1] != ':' || P[2] != '/') { return TEXT("Choose a folder on a drive of this PC, for example D:/MangoMotion."); }
	if (P.Len() > 100) { return TEXT("This path is too long. Choose a folder closer to the start of the drive, for example D:/MangoMotion."); }
	for (const TCHAR C : P.Mid(2))
	{
		if (!(C < 128 && (FChar::IsAlnum(C) || FCString::Strchr(TEXT("/ _-.()"), C)))) { return FString::Printf(TEXT("The folder name may only have plain letters, digits and spaces, not \"%c\"."), C); }
	}
	return P.Contains(TEXT("..")) || P.EndsWith(TEXT(".")) ? TEXT("Type the folder without dots, for example D:/MangoMotion.") : FString();
}

FString FMangoMotionHome::WhyNot(const FString& Path, bool bGpu)
{
	const FString P = CleanFolder(Path), Why = WhyNotPath(P);
	if (!Why.IsEmpty()) { return Why; }
	const uint64 Free = FreeSpace(P), Need = (bGpu ? 8 : 3) * GigaByte;
	if (Free == 0) { return FString::Printf(TEXT("There is no drive %s on this PC."), *P.Left(2)); }
	const TSharedPtr<IPlugin> Plugin = IPluginManager::Get().FindPlugin(TEXT("MangoMotion"));
	for (const FString& Own : { Plugin ? FPaths::ConvertRelativePathToFull(Plugin->GetBaseDir()) : FString(), FPaths::ConvertRelativePathToFull(FPaths::EngineDir()) })
	{
		if (!Own.IsEmpty() && (P + TEXT("/")).StartsWith(Own / TEXT(""))) { return TEXT("Choose a folder outside the plugin and outside Unreal, for example D:/MangoMotion."); }
	}
	if (HasOurFiles(P)) { return FString(); }
	if (!IsEmptyFolder(P)) { return TEXT("There are other files in this folder. Choose an empty or a new one."); }
	return Free < Need ? FString::Printf(TEXT("Not enough space on this drive: %d GB is needed. Choose another drive or make room."), (int32)(Need / GigaByte)) : FString();
}

bool FMangoMotionSetupEvent::Parse(const FString& Line, FMangoMotionSetupEvent& Out)
{
	const TSharedPtr<FJsonObject> Obj = ParseObject(Line);
	FString Event;
	if (!Obj || !Obj->TryGetStringField(TEXT("event"), Event)) { return false; }
	Out = FMangoMotionSetupEvent();
	Obj->TryGetStringField(TEXT("message"), Out.Message);
	if (Event == TEXT("step"))
	{
		Obj->TryGetNumberField(TEXT("index"), Out.Index);
		Obj->TryGetNumberField(TEXT("count"), Out.Count);
		return !Out.Message.IsEmpty();
	}
	if (Event == TEXT("progress"))
	{
		double V = 0.0;
		Out.Kind = EKind::Progress;
		if (!Obj->TryGetNumberField(TEXT("value"), V) || !FMath::IsFinite(V)) { return false; }
		Out.Value = (float)FMath::Clamp(V, 0.0, 1.0);
		return true;
	}
	if (Event == TEXT("done")) { Out.Kind = EKind::Done; Obj->TryGetStringField(TEXT("home"), Out.Home); return true; }
	if (Event != TEXT("error")) { return false; }
	Out.Kind = EKind::Error;
	Obj->TryGetStringField(TEXT("fix"), Out.Fix);
	if (Out.Message.IsEmpty()) { Out.Message = TEXT("Setup failed."); }
	return true;
}
