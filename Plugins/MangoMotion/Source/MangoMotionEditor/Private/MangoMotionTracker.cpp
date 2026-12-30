// Copyright 2026 Leon Boussen. All Rights Reserved.
#include "MangoMotionTracker.h"
#include "MangoMotionPerformer.h"
#include "MangoMotionProcess.h"
#include "MangoMotionSettings.h"
#include "Editor.h"
#include "EngineUtils.h"
#include "Dom/JsonObject.h"
#include "HAL/FileManager.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

namespace
{
	bool IsSafeArg(const FString& S) { return FMangoMotionProcess::IsSafeArg(S); }
	bool IsMode(const FString& M) { return M == TEXT("body") || M == TEXT("face") || M == TEXT("both"); }
	FString FileName(const FString& Name) { return FPaths::MakeValidFileName(Name, TEXT('_')); }
	bool IsHeight(float H) { return H == 0.f || (H >= 40.f && H <= 300.f); }
	FString HeightArg(float H) { return H > 0.f ? FString::Printf(TEXT(" --height %.1f"), H) : FString(); }
	const TCHAR* BadHeight = TEXT("The height is in centimetres, between 40 and 300");
}

bool FMangoMotionQuality::Parse(const FString& Line, FMangoMotionQuality& Out)
{
	const TSharedPtr<FJsonObject> Obj = ParseObject(Line);
	FString Event;
	if (!Obj || !Obj->TryGetStringField(TEXT("event"), Event) || Event != TEXT("quality")) { return false; }
	Out = FMangoMotionQuality();
	double V = 0.0;
	if (Obj->TryGetNumberField(TEXT("score"), V) && FMath::IsFinite(V)) { Out.Score = (float)FMath::Clamp(V, 0.0, 100.0); }
	Obj->TryGetStringArrayField(TEXT("advice"), Out.Advice);
	const TArray<TSharedPtr<FJsonValue>>* List = nullptr;
	if (Obj->TryGetArrayField(TEXT("cameras"), List))
	{
		for (const TSharedPtr<FJsonValue>& Value : *List)
		{
			const TSharedPtr<FJsonObject>* C = nullptr;
			FMangoMotionCameraQuality Cam;
			if (!Value.IsValid() || !Value->TryGetObject(C) || !(*C)->TryGetStringField(TEXT("id"), Cam.Id)) { continue; }
			(*C)->TryGetBoolField(TEXT("used"), Cam.bUsed);
			(*C)->TryGetStringField(TEXT("note"), Cam.Note);
			if ((*C)->TryGetNumberField(TEXT("reproj_px"), V)) { Cam.ReprojPx = (float)V; }
			if ((*C)->TryGetNumberField(TEXT("coverage"), V)) { Cam.Coverage = (float)V; }
			Out.Cameras.Add(MoveTemp(Cam));
		}
	}
	return true;
}

FString FMangoMotionQuality::Word() const
{
	return Score < 0.f ? TEXT("Unknown") : Score >= 85.f ? TEXT("Excellent") : Score >= 65.f ? TEXT("Good") : Score >= 40.f ? TEXT("Usable") : TEXT("Poor");
}

FString UMangoMotionTrackerSubsystem::GetTakesDirectory() { return UMangoMotionSettings::ResolvePath(GetDefault<UMangoMotionSettings>()->TakesDirectory); }

FString UMangoMotionTrackerSubsystem::SessionModeFromJson(const FString& Json, FString& OutError)
{
	const TSharedPtr<FJsonObject> Obj = ParseObject(Json);
	FString Kind;
	const TArray<TSharedPtr<FJsonValue>>* List = nullptr;
	if (!Obj || !Obj->TryGetStringField(TEXT("kind"), Kind) || Kind != TEXT("session") || !Obj->TryGetArrayField(TEXT("cameras"), List)) { OutError = TEXT("session.json is damaged"); return FString(); }
	int32 Body = 0, Face = 0;
	for (const TSharedPtr<FJsonValue>& V : *List)
	{
		const TSharedPtr<FJsonObject>* C = nullptr;
		if (!V.IsValid() || !V->TryGetObject(C)) { continue; }
		FString Role = TEXT("body");
		(*C)->TryGetStringField(TEXT("role"), Role);
		++(Role == TEXT("face") ? Face : Body);
	}
	if (!Body && !Face) { OutError = TEXT("This recording has no cameras in it"); return FString(); }
	return Body && Face ? TEXT("both") : Face ? TEXT("face") : TEXT("body");
}

FString UMangoMotionTrackerSubsystem::ResolveSessionMode(const FString& SessionDir, FString& OutError)
{
	FString Json;
	if (!FFileHelper::LoadFileToString(Json, *(SessionDir / TEXT("session.json")), FFileHelper::EHashOptions::None, FILEREAD_Silent))
	{
		OutError = FString::Printf(TEXT("%s is not a recording: it has no session.json"), *SessionDir);
		return FString();
	}
	return SessionModeFromJson(Json, OutError);
}

TMap<FString, FString> UMangoMotionTrackerSubsystem::GetSessionLabels(const FString& SessionDir)
{
	TMap<FString, FString> Labels;
	FString Json;
	const TArray<TSharedPtr<FJsonValue>>* List = nullptr;
	if (!FFileHelper::LoadFileToString(Json, *(SessionDir / TEXT("session.json")), FFileHelper::EHashOptions::None, FILEREAD_Silent)) { return Labels; }
	const TSharedPtr<FJsonObject> Obj = ParseObject(Json);
	if (!Obj || !Obj->TryGetArrayField(TEXT("cameras"), List)) { return Labels; }
	for (const TSharedPtr<FJsonValue>& V : *List)
	{
		const TSharedPtr<FJsonObject>* C = nullptr;
		FString Id, Label;
		if (V.IsValid() && V->TryGetObject(C) && (*C)->TryGetStringField(TEXT("id"), Id) && (*C)->TryGetStringField(TEXT("label"), Label) && !Label.IsEmpty()) { Labels.Add(Id, Label); }
	}
	return Labels;
}

float UMangoMotionTrackerSubsystem::GetFaceStart(const FString& SessionDir)
{
	FString Json, Role;
	const TArray<TSharedPtr<FJsonValue>>* List = nullptr;
	FFileHelper::LoadFileToString(Json, *(SessionDir / TEXT("session.json")), FFileHelper::EHashOptions::None, FILEREAD_Silent);
	const TSharedPtr<FJsonObject> Obj = ParseObject(Json);
	if (!Obj || !Obj->TryGetArrayField(TEXT("cameras"), List)) { return 0.f; }
	for (const TSharedPtr<FJsonValue>& V : *List)
	{
		const TSharedPtr<FJsonObject>* C = nullptr;
		double Start = 0.0;
		if (V.IsValid() && V->TryGetObject(C) && (*C)->TryGetStringField(TEXT("role"), Role) && Role == TEXT("face") && (*C)->TryGetNumberField(TEXT("start"), Start)) { return (float)Start; }
	}
	return 0.f;
}

bool UMangoMotionTrackerSubsystem::Refuse(const FString& Why) { if (!IsRunning()) { Status = Why; } return false; }

bool UMangoMotionTrackerSubsystem::Launch(EMangoMotionJob NewJob, const FString& Args)
{
	if (IsRunning()) { return false; }
	IFileManager::Get().MakeDirectory(*GetTakesDirectory(), true);
	Process = MakeShared<FMangoMotionProcess>();
	if (!Process->Start(Args, Status)) { Process.Reset(); return false; }
	Job = NewJob;
	bFailed = false; StopRequested = 0.0; Progress = 0.f;
	if (Job != EMangoMotionJob::Devices && Job != EMangoMotionJob::Export) { Files.Reset(); Quality = FMangoMotionQuality(); }
	Exported.Reset();
	Status = TEXT("Starting tracker...");
	Ticker = FTSTicker::GetCoreTicker().AddTicker(FTickerDelegate::CreateUObject(this, &UMangoMotionTrackerSubsystem::Tick), 0.1f);
	return true;
}

bool UMangoMotionTrackerSubsystem::TrackVideo(const FString& Mode, const FString& VideoPath, const FString& TakeName)
{
	if (!IsMode(Mode) || !IsSafeArg(VideoPath) || !IsSafeArg(TakeName) || !FPaths::FileExists(VideoPath)) { return Refuse(TEXT("Choose an existing video and a take name")); }
	return Launch(EMangoMotionJob::Video, FString::Printf(TEXT("offline --mode %s --input \"%s\" --out-dir \"%s\" --name \"%s\""), *Mode, *VideoPath, *GetTakesDirectory(), *FileName(TakeName)));
}

bool UMangoMotionTrackerSubsystem::StartLive(const FString& Mode, const FString& Source, bool bRecord, const FString& TakeName)
{
	if (IsRunning()) { return false; }
	if (!IsMode(Mode) || !IsSafeArg(Source) || (bRecord && !IsSafeArg(TakeName))) { return Refuse(TEXT("Choose a camera and a take name")); }
	StopFile = FMangoMotionProcess::NewStopFile();
	FString Args = FString::Printf(TEXT("live --mode %s --source \"%s\" --port %d --preview --stop-file \"%s\""), *Mode, *Source, GetDefault<UMangoMotionSettings>()->LivePort, *StopFile);
	if (bRecord) { Args += FString::Printf(TEXT(" --record \"%s\" --name \"%s\""), *GetTakesDirectory(), *FileName(TakeName)); }
	return Launch(EMangoMotionJob::Live, Args);
}

bool UMangoMotionTrackerSubsystem::MakeSession(const TArray<FString>& Videos, const FString& FaceVideo, const FString& Name, float HeightCm)
{
	if (!IsSafeArg(Name)) { return Refuse(TEXT("Type a scene name first")); }
	if (!IsHeight(HeightCm)) { return Refuse(BadHeight); }
	if (Videos.IsEmpty()) { return Refuse(TEXT("Add at least one video of the whole body")); }
	TArray<FString> All = Videos;
	if (!FaceVideo.IsEmpty()) { All.Add(FaceVideo); }
	for (const FString& V : All) { if (!IsSafeArg(V) || !FPaths::FileExists(V)) { return Refuse(FString::Printf(TEXT("Video not found: %s"), *V)); } }
	if (IsRunning()) { return false; }
	const FString Out = GetTakesDirectory();
	FString Args = FString::Printf(TEXT("session --out \"%s\" --name \"%s\"%s"), *Out, *FileName(Name), *HeightArg(HeightCm));
	if (!FaceVideo.IsEmpty()) { Args += FString::Printf(TEXT(" --face \"%s\""), *FaceVideo); }
	for (const FString& V : Videos) { Args += FString::Printf(TEXT(" \"%s\""), *V); }
	SessionPath = Out / FileName(Name);
	return Launch(EMangoMotionJob::MakeSession, Args);
}

bool UMangoMotionTrackerSubsystem::ProcessSession(const FString& SessionDir, const FString& TakeName, float HeightCm, const FString& Mode)
{
	FString Dir = SessionDir, Why;
	FPaths::NormalizeDirectoryName(Dir);
	if (Dir.IsEmpty()) { return Refuse(TEXT("Record something first, or open an earlier recording")); }
	if (!IsSafeArg(Dir) || !IsSafeArg(TakeName)) { return Refuse(TEXT("Type a scene name first")); }
	if (!IsHeight(HeightCm)) { return Refuse(BadHeight); }
	const FString Auto = ResolveSessionMode(Dir, Why);
	if (Auto.IsEmpty()) { return Refuse(Why); }
	const FString Use = Mode == TEXT("auto") ? Auto : Mode;
	if (!IsMode(Use)) { return Refuse(TEXT("Mode is auto, body, face or both")); }
	if (IsRunning()) { return false; }
	SessionPath = Dir;
	return Launch(EMangoMotionJob::Session, FString::Printf(TEXT("multi --session \"%s\" --out-dir \"%s\" --name \"%s\" --mode %s%s"), *Dir, *GetTakesDirectory(), *FileName(TakeName), *Use, *HeightArg(HeightCm)));
}

bool UMangoMotionTrackerSubsystem::ExportBvh(const TArray<FString>& TakeFiles, const FString& OutFile)
{
	FString Args = TEXT("export");
	for (const FString& T : TakeFiles)
	{
		if (!IsSafeArg(T) || !FPaths::FileExists(T)) { return Refuse(FString::Printf(TEXT("Take file not found: %s"), *T)); }
		Args += FString::Printf(TEXT(" --take \"%s\""), *T);
	}
	if (TakeFiles.IsEmpty()) { return Refuse(TEXT("Nothing to export yet")); }
	if (!IsSafeArg(OutFile) || !OutFile.EndsWith(TEXT(".bvh"))) { return Refuse(TEXT("The export file must end in .bvh")); }
	IFileManager::Get().MakeDirectory(*FPaths::GetPath(OutFile), true);
	return Launch(EMangoMotionJob::Export, Args + FString::Printf(TEXT(" --out \"%s\""), *OutFile));
}

bool UMangoMotionTrackerSubsystem::RefreshDevices() { return Launch(EMangoMotionJob::Devices, TEXT("devices")); }

void UMangoMotionTrackerSubsystem::Stop()
{
	if (!IsRunning() || StopRequested > 0.0) { return; }
	StopRequested = FPlatformTime::Seconds();
	Status = TEXT("Stopping...");
	// Live jobs get time to save their recording; anything else has nothing worth keeping.
	if (IsLive()) { delete IFileManager::Get().CreateFileWriter(*StopFile); }
	else { Process->Kill(); bFailed = true; Status = TEXT("Cancelled"); }
}

void UMangoMotionTrackerSubsystem::HandleLine(const FString& Line)
{
	const TSharedPtr<FJsonObject> Obj = ParseObject(Line);
	FString Event;
	if (!Obj || !Obj->TryGetStringField(TEXT("event"), Event)) { return; }
	if (Event == TEXT("progress")) { double V = 0; Obj->TryGetNumberField(TEXT("value"), V); Progress = (float)V; }
	else if (Event == TEXT("status")) { Obj->TryGetStringField(TEXT("message"), Status); }
	else if (Event == TEXT("quality")) { FMangoMotionQuality::Parse(Line, Quality); }
	else if (Event == TEXT("done"))
	{
		TArray<FString> Made;
		Obj->TryGetStringArrayField(TEXT("files"), Made);
		for (FString& F : Made) { FPaths::NormalizeFilename(F); }
		Progress = 1.f;
		if (Job == EMangoMotionJob::Export) { Exported = Made; }
		else if (Job == EMangoMotionJob::MakeSession)
		{
			// The tool may have picked another folder name to keep an older recording.
			for (const FString& F : Made)
			{
				if (FPaths::GetCleanFilename(F) == TEXT("session.json")) { SessionPath = FPaths::GetPath(F); }
				else if (FPaths::FileExists(F / TEXT("session.json"))) { SessionPath = F; }
			}
		}
		else { Files = Made; }
	}
	else if (Event == TEXT("error"))
	{
		Obj->TryGetStringField(TEXT("message"), Status); bFailed = true;
		UE_LOG(LogMangoMotionTracker, Warning, TEXT("Tracker: %s"), *Status);
	}
	else if (Event == TEXT("devices"))
	{
		Devices.Reset();
		const TArray<TSharedPtr<FJsonValue>>* List = nullptr;
		if (Obj->TryGetArrayField(TEXT("devices"), List))
		{
			for (const TSharedPtr<FJsonValue>& V : *List)
			{
				const TSharedPtr<FJsonObject>* D = nullptr;
				int32 Index = 0; FString Name;
				if (V->TryGetObject(D) && (*D)->TryGetNumberField(TEXT("index"), Index)) { (*D)->TryGetStringField(TEXT("name"), Name); Devices.Add(FString::Printf(TEXT("%d: %s"), Index, *Name)); }
			}
		}
	}
}

bool UMangoMotionTrackerSubsystem::Tick(float)
{
	int32 Code = -1;
	if (Process->Pump([this](const FString& Line) { HandleLine(Line); }, Code))
	{
		if (StopRequested > 0.0 && FPlatformTime::Seconds() - StopRequested > 20.0) { Process->Kill(); bFailed = true; }
		return true;
	}
	const bool bOk = Code == 0 && !bFailed;
	if (!bOk && StopRequested == 0.0) { Process->LogTail(); }
	Process.Reset();
	if (!StopFile.IsEmpty()) { IFileManager::Get().Delete(*StopFile, false, true, true); StopFile.Reset(); }
	if (bOk) { Status = Job == EMangoMotionJob::Devices ? TEXT("Ready") : TEXT("Finished"); if (Job == EMangoMotionJob::Devices) { Progress = 0.f; } }
	else if (!bFailed) { Status = FString::Printf(TEXT("The tracker stopped unexpectedly (code %d). Details are in the Output Log."), Code); }
	// A copy: saving assets ticks the editor, and a script may start the next job meanwhile.
	OnFinished.Broadcast(bOk, TArray<FString>(Files));
	return false;
}

void UMangoMotionTrackerSubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);
	LiveTicker = FTSTicker::GetCoreTicker().AddTicker(FTickerDelegate::CreateUObject(this, &UMangoMotionTrackerSubsystem::TickLiveCharacters));
	if (GEditor)
	{
		GEditor->ShouldDisableCPUThrottlingDelegates.Add(UEditorEngine::FShouldDisableCPUThrottling::CreateUObject(this, &UMangoMotionTrackerSubsystem::IsLive));
		ThrottleHandle = GEditor->ShouldDisableCPUThrottlingDelegates.Last().GetHandle();
	}
}

bool UMangoMotionTrackerSubsystem::TickLiveCharacters(float)
{
	UWorld* World = IsLive() && GEditor && !GEditor->PlayWorld ? GEditor->GetEditorWorldContext().World() : nullptr;
	if (!World) { return true; }
	bool bAny = false;
	for (TActorIterator<AMangoMotionPerformer> It(World); It; ++It) { if (It->bLivePreview) { It->RefreshPose(); bAny = true; } }
	if (bAny) { GEditor->RedrawLevelEditingViewports(false); }
	return true;
}

void UMangoMotionTrackerSubsystem::Deinitialize()
{
	FTSTicker::RemoveTicker(LiveTicker);
	if (GEditor) { GEditor->ShouldDisableCPUThrottlingDelegates.RemoveAll([this](const UEditorEngine::FShouldDisableCPUThrottling& D) { return D.GetHandle() == ThrottleHandle; }); }
	FTSTicker::RemoveTicker(Ticker);
	Process.Reset();
	Super::Deinitialize();
}
