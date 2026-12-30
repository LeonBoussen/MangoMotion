// Copyright 2026 Leon Boussen. All Rights Reserved.
#pragma once

#include "Widgets/SCompoundWidget.h"
#include "UObject/SoftObjectPtr.h"
#include "Containers/Ticker.h"

class AActor;
class SVerticalBox;
class UAnimSequence;
class ULevelSequence;
class UMangoMotionSetupSubsystem;
class UMangoMotionStudioSubsystem;
class UMangoMotionTrackerSubsystem;
struct FMangoMotionCamera;

/** The Mango Motion tab: 1 record or add video, 2 process, 3 cutscene, 4 export. */
class SMangoMotionPanel : public SCompoundWidget
{
public:
	SLATE_BEGIN_ARGS(SMangoMotionPanel) {}
	SLATE_END_ARGS()
	void Construct(const FArguments&);
	virtual ~SMangoMotionPanel();

private:
	enum ESource : int32 { Cameras, Files, Single };
	struct FPass { FString Mode; FString Video; FSoftObjectPath Mesh; FSoftObjectPath Anim; bool bRecord = true; };
	struct FVideo { FString Path; bool bFace = false; };

	TSharedRef<SWidget> BuildCameras();
	TSharedRef<SWidget> BuildCameraRow(const FString& Id);
	TSharedRef<SWidget> BuildRecordBar();
	TSharedRef<SWidget> BuildFiles();
	TSharedRef<SWidget> BuildPass(FPass& Pass, const FText& Title, const FText& Hint);
	TSharedRef<SWidget> BuildSingle();
	TSharedRef<SWidget> BuildProcess();
	TSharedRef<SWidget> BuildCutscene();
	TSharedRef<SWidget> BuildExport();
	TSharedRef<SWidget> BuildSettings();
	TSharedRef<SWidget> AssetPicker(UClass* Class, FSoftObjectPath& Path, TFunction<void()> OnPicked = nullptr);

	EActiveTimerReturnType Refresh(double, float);
	void OnSetupReady();
	void WatchSetup();
	/** What the open project still needs for the chosen characters. */
	void RebuildCheck();
	/** The chosen mesh becomes the default of this project. */
	void KeepMesh(const FPass& Pass);
	void RebuildVideos();
	void RebuildQuality();
	void AddVideos(const TArray<FString>& Paths);
	TArray<FString> PickVideos(bool bMany, const FString& Start);
	void OnFinished(bool bOk, const TArray<FString>& TakeFiles);
	void OnSessionReady(const FString& Path);
	/** False when a take could not be imported or saved; Message says why. */
	bool Import(const TArray<FString>& TakeFiles, const FString& Scene);
	void Process();
	bool BuildCutsceneNow();

	// The face layer: choose a camera, record while the cutscene plays, and the result is added to it.
	enum class EFaceStep : uint8 { Closed, Choose, Camera, Recording, Arriving, Working };
	enum class EFaceKind : uint8 { Animation, Webcam, Phone, File };
	struct FFaceSource { EFaceKind Kind; int32 Index = 0; FString Label; };
	TSharedRef<SWidget> BuildFace();
	void OpenFace();
	void CloseFace();
	void RebuildFaceSources();
	void FaceAction();
	bool TickFace(float);
	void WatchFaceCamera();
	void PlayAlong();
	void StopPlayback();
	void FaceSay(const FString& Text, bool bProblem = false) { FaceNote = Text; bFaceProblem = bProblem; }
	void FinishFace(const TArray<FString>& TakeFiles);
	bool ApplyFace(UAnimSequence* Anim);
	/** Empty when a face can be added to the chosen cutscene, else what to do first. */
	FString WhyNoFace() const;
	/** The character of this cutscene that has a face. */
	AActor* FindFaceActor(const ULevelSequence* Sequence) const;
	ULevelSequence* FaceTarget() const;
	/** Scene name behind the chosen cutscene: LS_Fight -> Fight */
	FString FaceScene() const;
	void AddCharacter();
	void ExportFbx(FPass& Pass);
	void ExportBvh();
	/** The selected actor, or the only performer in the level. */
	class AActor* FindCharacter() const;
	/** 0 = not filled in, -1 = not a height */
	float HeightCm() const;
	const FMangoMotionCamera* Camera(const FString& Id) const;
	static UMangoMotionTrackerSubsystem* Tracker();
	static UMangoMotionStudioSubsystem* Studio();
	static UMangoMotionSetupSubsystem* Setup();

	EFaceStep FaceStep = EFaceStep::Closed;
	TArray<TSharedPtr<FFaceSource>> FaceSources;
	TSharedPtr<FFaceSource> FaceSource;
	TSharedPtr<class SComboBox<TSharedPtr<FFaceSource>>> FaceBox;
	TSharedPtr<class SWrapBox> FaceCameraList;
	FSoftObjectPath FaceSequence;
	FString FaceNote, FaceCamera, FaceSession, CutsceneNote, FaceKey;
	TSet<FString> FaceSeen;
	FTSTicker::FDelegateHandle FaceTicker;
	float FacePlayStart = -1.f, FacePlayFrom = 0.f, FacePlayLength = 0.f;
	int32 FaceUsb = INDEX_NONE, FaceLoop = 0;
	bool bFaceProblem = false, bFaceJob = false, bFaceDrop = false, bFaceTurnOff = false, bFacePlayAlong = true, bFaceOwnsStudio = false, bFaceApplied = false;

	FPass Body, Face;
	FString Name = TEXT("Scene01"), Folder = TEXT("/Game/Mocap"), Message, Height, SessionDir, ExportDir, CameraKey, UsbKey;
	TArray<FVideo> Videos;
	int32 Source = Cameras;
	float FaceOffset = 0.f;
	int32 Countdown = 5;
	bool bRootMotion = false, bHeadRotation = false, bExportMesh = true, bProcessNext = false, bFaceFromSession = false;
	/** Only what this panel started is imported under its scene name; scripts and MCP import their own. */
	bool bOwnJob = false;
	TSharedPtr<FString> Webcam;
	TArray<TSharedPtr<FString>> Webcams;
	TSharedPtr<class SComboBox<TSharedPtr<FString>>> WebcamBox;
	TSharedPtr<SVerticalBox> CameraList, VideoList, QualityBox;
	TSharedPtr<class SWrapBox> UsbList;
	TSharedPtr<class SEditableTextBox> PasteBox;
	TSharedPtr<class SScrollBox> Scroll;
	TSharedPtr<class SMangoMotionSetup> SetupView;
	TSharedPtr<SVerticalBox> CheckBox;
	FString CheckKey = TEXT("-"), CheckProblem;
	uint32 Refreshes = 0;
	bool bShowSetup = false;
};
