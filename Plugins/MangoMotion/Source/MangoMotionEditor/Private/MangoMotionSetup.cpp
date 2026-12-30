// Copyright 2026 Leon Boussen. All Rights Reserved.
#include "MangoMotionSetup.h"
#include "MangoMotionHome.h"
#include "MangoMotionProcess.h"
#include "HAL/PlatformMisc.h"
#include "HAL/PlatformProcess.h"
#include "Misc/Paths.h"

void UMangoMotionSetupSubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);
	Refresh();
}

void UMangoMotionSetupSubsystem::Deinitialize()
{
	FTSTicker::RemoveTicker(Ticker);
	Process.Reset();
	Super::Deinitialize();
}

EMangoMotionSetupState UMangoMotionSetupSubsystem::GetState() const { return Process ? EMangoMotionSetupState::Running : State; }

void UMangoMotionSetupSubsystem::Refresh()
{
	const FMangoMotionHome Found = FMangoMotionHome::Find();
	State = Found.Check(bGpu);
	Home = State == EMangoMotionSetupState::Missing ? FString() : Found.Dir;
}

bool UMangoMotionSetupSubsystem::Fail(const FString& What, const FString& ToDo)
{
	Error = What; Fix = ToDo;
	UE_LOG(LogMangoMotionTracker, Warning, TEXT("Setup: %s %s"), *What, *ToDo);
	return false;
}

bool UMangoMotionSetupSubsystem::StartSetup(const FString& Dir, bool bWithGpu, const FString& OwnPython)
{
	if (Process) { return false; }
	Error.Reset(); Fix.Reset(); Step.Reset();
	Progress = 0.f; bDone = bCancelled = false;
	const FString Why = FMangoMotionHome::WhyNot(Dir, bWithGpu), Script = FMangoMotionHome::SetupScript(), Mine = OwnPython.TrimStartAndEnd().TrimQuotes();
	if (!Why.IsEmpty()) { return Fail(TEXT("This folder cannot be used."), Why); }
	if (!FPaths::FileExists(Script)) { return Fail(TEXT("The plugin is incomplete: its setup file is missing."), TEXT("Install the Mango Motion plugin again.")); }
	if (!Mine.IsEmpty() && (!FMangoMotionProcess::IsSafeArg(Mine) || !FPaths::FileExists(Mine))) { return Fail(TEXT("Your own Python was not found."), TEXT("Choose python.exe of Python 3.12 under Advanced, or leave it empty.")); }
	FString Target = Dir.TrimStartAndEnd().TrimQuotes();
	FPaths::NormalizeDirectoryName(Target);
	FString Args = FString::Printf(TEXT("-NoProfile -ExecutionPolicy Bypass -File \"%s\" -Dir \"%s\" -Json"), *Script, *Target);
	if (bWithGpu) { Args += TEXT(" -Gpu"); }
	if (!Mine.IsEmpty()) { Args += FString::Printf(TEXT(" -Python \"%s\""), *Mine); }
	const FString Shell = FPlatformMisc::GetEnvironmentVariable(TEXT("SystemRoot")) / TEXT("System32/WindowsPowerShell/v1.0/powershell.exe");
	FString StartError;
	Process = MakeShared<FMangoMotionProcess>();
	if (!Process->Run(Shell, Args, FPlatformProcess::UserTempDir(), StartError))
	{
		Process.Reset();
		return Fail(TEXT("Windows PowerShell could not be started."), TEXT("Restart the PC and try again. On a company PC, ask whether PowerShell is blocked."));
	}
	Step = TEXT("Starting...");
	Ticker = FTSTicker::GetCoreTicker().AddTicker(FTickerDelegate::CreateUObject(this, &UMangoMotionSetupSubsystem::Tick), 0.1f);
	return true;
}

void UMangoMotionSetupSubsystem::CancelSetup()
{
	if (!Process) { return; }
	FTSTicker::RemoveTicker(Ticker);
	Process.Reset();
	bCancelled = true;
	Step.Reset();
	Refresh();
}

void UMangoMotionSetupSubsystem::HandleLine(const FString& Line)
{
	using EKind = FMangoMotionSetupEvent::EKind;
	FMangoMotionSetupEvent E;
	if (!FMangoMotionSetupEvent::Parse(Line, E)) { return; }
	switch (E.Kind)
	{
	case EKind::Step:
		Step = E.Count > 0 ? FString::Printf(TEXT("Step %d of %d: %s"), E.Index, E.Count, *E.Message) : E.Message;
		UE_LOG(LogMangoMotionTracker, Display, TEXT("Setup: %s"), *Step);
		break;
	case EKind::Progress: Progress = FMath::Max(Progress, E.Value); break;
	case EKind::Done: bDone = true; Progress = 1.f; break;
	case EKind::Error: Fail(E.Message, E.Fix); break;
	}
}

bool UMangoMotionSetupSubsystem::Tick(float)
{
	int32 Code = -1;
	if (Process->Pump([this](const FString& Line) { HandleLine(Line); }, Code)) { return true; }
	const bool bOk = bDone && Code == 0 && Error.IsEmpty();
	if (!bOk) { Process->LogTail(); }
	Process.Reset();
	Step.Reset();
	Refresh();
	if (bOk && State == EMangoMotionSetupState::Ready) { OnReady.Broadcast(); return false; }
	if (Error.IsEmpty())
	{
		if (bOk) { Fail(TEXT("Setup finished, but the result does not fit this version of the plugin."), TEXT("Install the Mango Motion plugin again, then try again.")); }
		else { Fail(FString::Printf(TEXT("Setup stopped before it was done (code %d)."), Code), TEXT("Check the internet connection and try again. It continues where it stopped. Details are in the Output Log.")); }
	}
	return false;
}
