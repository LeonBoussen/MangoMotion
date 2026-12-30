// Copyright 2026 Leon Boussen. All Rights Reserved.
#pragma once

#include "EditorSubsystem.h"
#include "Containers/Ticker.h"
#include "MangoMotionTracker.generated.h"

DECLARE_MULTICAST_DELEGATE_TwoParams(FOnMangoMotionTrackerFinished, bool /*bSuccess*/, const TArray<FString>& /*TakeFiles*/);

UENUM(BlueprintType)
enum class EMangoMotionJob : uint8 { None, Devices, Video, Live, MakeSession, Session, Export };

/** How well the cameras of a session agreed, from the "quality" event. */
USTRUCT(BlueprintType)
struct MANGOMOTIONEDITOR_API FMangoMotionCameraQuality
{
	GENERATED_BODY()
	UPROPERTY(BlueprintReadOnly, Category="Mango Motion") FString Id;
	UPROPERTY(BlueprintReadOnly, Category="Mango Motion") bool bUsed = false;
	/** Average distance between the solved body and what this camera saw, in pixels; -1 when unknown */
	UPROPERTY(BlueprintReadOnly, Category="Mango Motion") float ReprojPx = -1.f;
	/** Part of the time the performer was in view, 0..1; -1 when unknown */
	UPROPERTY(BlueprintReadOnly, Category="Mango Motion") float Coverage = -1.f;
	UPROPERTY(BlueprintReadOnly, Category="Mango Motion") FString Note;
};

USTRUCT(BlueprintType)
struct MANGOMOTIONEDITOR_API FMangoMotionQuality
{
	GENERATED_BODY()
	/** 0..100, or -1 when there is no score */
	UPROPERTY(BlueprintReadOnly, Category="Mango Motion") float Score = -1.f;
	UPROPERTY(BlueprintReadOnly, Category="Mango Motion") TArray<FString> Advice;
	UPROPERTY(BlueprintReadOnly, Category="Mango Motion") TArray<FMangoMotionCameraQuality> Cameras;

	static bool Parse(const FString& Line, FMangoMotionQuality& Out);
	/** "Excellent", "Good", "Usable" or "Poor" */
	FString Word() const;
};

/** Runs the Python tracker as a child process and follows its progress. One job at a time. */
UCLASS()
class MANGOMOTIONEDITOR_API UMangoMotionTrackerSubsystem : public UEditorSubsystem
{
	GENERATED_BODY()
public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
	virtual void Deinitialize() override;

	/** Track a video file. Mode is body, face or both. */
	UFUNCTION(BlueprintCallable, Category="Mango Motion")
	bool TrackVideo(const FString& Mode, const FString& VideoPath, const FString& TakeName);

	/** Stream live from a camera index ("0") or a video file. With bRecord a take file is written as well. */
	UFUNCTION(BlueprintCallable, Category="Mango Motion")
	bool StartLive(const FString& Mode, const FString& Source, bool bRecord, const FString& TakeName);

	/** Turn ordinary videos of the same performance into a session folder. FaceVideo is an optional close-up. HeightCm 0 = unknown. */
	UFUNCTION(BlueprintCallable, Category="Mango Motion")
	bool MakeSession(const TArray<FString>& Videos, const FString& FaceVideo, const FString& Name, float HeightCm = 0.f);

	/** Solve a session folder into take files. Mode is body, face, both or auto (both when there is a face camera). */
	UFUNCTION(BlueprintCallable, Category="Mango Motion")
	bool ProcessSession(const FString& SessionDir, const FString& TakeName, float HeightCm = 0.f, const FString& Mode = TEXT("auto"));

	/** Write take files as a BVH file for Blender, Maya, MotionBuilder and others. */
	UFUNCTION(BlueprintCallable, Category="Mango Motion")
	bool ExportBvh(const TArray<FString>& TakeFiles, const FString& OutFile);

	UFUNCTION(BlueprintCallable, Category="Mango Motion")
	void Stop();

	UFUNCTION(BlueprintCallable, Category="Mango Motion")
	bool RefreshDevices();

	UFUNCTION(BlueprintPure, Category="Mango Motion") bool IsRunning() const { return Process.IsValid(); }
	UFUNCTION(BlueprintPure, Category="Mango Motion") bool IsLive() const { return IsRunning() && Job == EMangoMotionJob::Live; }
	UFUNCTION(BlueprintPure, Category="Mango Motion") float GetProgress() const { return Progress; }
	UFUNCTION(BlueprintPure, Category="Mango Motion") FString GetStatus() const { return Status; }
	UFUNCTION(BlueprintPure, Category="Mango Motion") TArray<FString> GetLastTakeFiles() const { return Files; }
	UFUNCTION(BlueprintPure, Category="Mango Motion") EMangoMotionJob GetJob() const { return Job; }
	/** Folder made by MakeSession, or the one given to ProcessSession. */
	UFUNCTION(BlueprintPure, Category="Mango Motion") FString GetSessionPath() const { return SessionPath; }
	UFUNCTION(BlueprintPure, Category="Mango Motion") FMangoMotionQuality GetQuality() const { return Quality; }
	UFUNCTION(BlueprintPure, Category="Mango Motion") TArray<FString> GetExportedFiles() const { return Exported; }
	/** "0: Integrated Camera", ... */
	const TArray<FString>& GetDevices() const { return Devices; }

	UFUNCTION(BlueprintPure, Category="Mango Motion") static FString GetTakesDirectory();
	/** The mode "auto" stands for, from the roles in session.json. Empty with OutError set when the folder is not a session. */
	static FString ResolveSessionMode(const FString& SessionDir, FString& OutError);
	/** Camera id -> the name the user gave it. */
	static TMap<FString, FString> GetSessionLabels(const FString& SessionDir);
	/** When the first picture of the face camera was taken, in seconds of the recording's clock. */
	static float GetFaceStart(const FString& SessionDir);
	static FString SessionModeFromJson(const FString& Json, FString& OutError);
	FOnMangoMotionTrackerFinished OnFinished;

private:
	bool Launch(EMangoMotionJob NewJob, const FString& Args);
	bool Refuse(const FString& Why);
	bool Tick(float);
	/** The editor stops animating the level when another window, such as the camera preview, has focus. */
	bool TickLiveCharacters(float);
	void HandleLine(const FString& Line);

	TSharedPtr<class FMangoMotionProcess> Process;
	EMangoMotionJob Job = EMangoMotionJob::None;
	FMangoMotionQuality Quality;
	FTSTicker::FDelegateHandle Ticker, LiveTicker;
	FDelegateHandle ThrottleHandle;
	FString StopFile, SessionPath, Status = TEXT("Idle");
	TArray<FString> Files, Devices, Exported;
	float Progress = 0.f;
	double StopRequested = 0.0;
	bool bFailed = false;
};
