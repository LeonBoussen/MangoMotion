// Copyright 2026 Leon Boussen. All Rights Reserved.
#include "MangoMotionEditorLibrary.h"
#include "MangoMotionLiveLinkSource.h"
#include "MangoMotionSettings.h"
#include "MangoMotionSolver.h"
#include "MangoMotionTracker.h"
#include "Animation/AnimData/IAnimationDataController.h"
#include "Animation/AnimSequence.h"
#include "Animation/Skeleton.h"
#include "AssetRegistry/AssetRegistryModule.h"
#include "AssetExportTask.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/SkeletalMesh.h"
#include "Exporters/AnimSequenceExporterFBX.h"
#include "Exporters/FbxExportOption.h"
#include "Features/IModularFeatures.h"
#include "FileHelpers.h"
#include "HAL/FileManager.h"
#include "ILiveLinkClient.h"
#include "LevelSequence.h"
#include "Misc/PackageName.h"
#include "Misc/Paths.h"
#include "MovieScene.h"
#include "Sections/MovieSceneSkeletalAnimationSection.h"
#include "Tracks/MovieSceneSkeletalAnimationTrack.h"
#include "UObject/MetaData.h"
#include "UObject/Package.h"
#include "UObject/StrongObjectPtr.h"

#define LOCTEXT_NAMESPACE "MangoMotionEditor"
DEFINE_LOG_CATEGORY_STATIC(LogMangoMotion, Log, All);

namespace
{
	const TCHAR* TakeTag = TEXT("MangoMotionTake");

	template<class T> T* FindOrCreateAsset(const FString& Folder, const FString& Name, bool& bCreated)
	{
		const FString Path = Folder / Name;
		FText Reason;
		if (!FPackageName::IsValidLongPackageName(Path, false, &Reason)) { UE_LOG(LogMangoMotion, Error, TEXT("Bad asset path %s: %s"), *Path, *Reason.ToString()); return nullptr; }
		UObject* Existing = StaticLoadObject(UObject::StaticClass(), nullptr, *(Path + TEXT(".") + Name), nullptr, LOAD_NoWarn | LOAD_Quiet);
		bCreated = Existing == nullptr;
		if (Existing)
		{
			T* Typed = Cast<T>(Existing);
			if (!Typed) { UE_LOG(LogMangoMotion, Error, TEXT("%s exists and is a %s"), *Path, *Existing->GetClass()->GetName()); }
			return Typed;
		}
		UPackage* Package = CreatePackage(*Path);
		return NewObject<T>(Package, *Name, RF_Public | RF_Standalone | RF_Transactional);
	}

	void BakeBody(IAnimationDataController& Controller, const FMangoMotionTake& Take, const FMangoMotionSolver& Solver, bool bRootMotion, bool bSkipTwist)
	{
		const FMangoMotionCalibration Cal = FMangoMotionCalibration::Measure(Take.Body);
		const int32 Num = Take.Body.Num();
		const TArray<int32>& Driven = Solver.GetDrivenBones();
		TArray<TArray<FVector>> Pos; TArray<TArray<FQuat>> Rot;
		Pos.SetNum(Driven.Num()); Rot.SetNum(Driven.Num());
		TArray<FTransform> Local;
		for (const FMangoMotionBodyFrame& Frame : Take.Body)
		{
			Solver.Solve(Frame, Cal, bRootMotion, Local);
			for (int32 d = 0; d < Driven.Num(); ++d)
			{
				FQuat Q = Local[Driven[d]].GetRotation();
				if (Rot[d].Num()) { Q.EnforceShortestArcWith(Rot[d].Last()); }
				Pos[d].Add(Local[Driven[d]].GetLocation());
				Rot[d].Add(Q);
			}
		}
		for (int32 d = 0; d < Driven.Num(); ++d)
		{
			const FName Bone = Solver.GetBoneNames()[Driven[d]];
			if (bSkipTwist && Bone.ToString().Contains(TEXT("_twist_"))) { continue; }
			TArray<FVector> Scale; Scale.Init(FVector::OneVector, Num);
			Controller.AddBoneCurve(Bone, false);
			Controller.SetBoneTrackKeys(Bone, Pos[d], Rot[d], Scale, false);
		}
	}

	void AddCurve(IAnimationDataController& Controller, FName Name, const TArray<float>& Values, double Fps)
	{
		const FAnimationCurveIdentifier Id(Name, ERawCurveTrackTypes::RCT_Float);
		TArray<FRichCurveKey> Keys;
		Keys.Reserve(Values.Num());
		for (int32 i = 0; i < Values.Num(); ++i) { Keys.Emplace((float)(i / Fps), Values[i]); }
		Controller.AddCurve(Id, AACF_DefaultCurve, false);
		Controller.SetCurveKeys(Id, Keys, false);
	}

	void BakeFace(IAnimationDataController& Controller, const FMangoMotionTake& Take, bool bMetaHuman, bool bHead)
	{
		const int32 Num = Take.Face.Num();
		TMap<FName, TArray<float>> Curves;
		auto Track = [&](FName N) -> TArray<float>& { TArray<float>& A = Curves.FindOrAdd(N); if (A.IsEmpty()) { A.Init(0.f, Num); } return A; };
		TMap<FName, float> Controls;
		for (int32 f = 0; f < Num; ++f)
		{
			if (bMetaHuman) { MangoMotion::ArkitToMetaHuman(Take.CurveNames, Take.Face[f].Weights, Controls); for (const auto& C : Controls) { Track(C.Key)[f] = C.Value; } }
			else { for (int32 c = 0; c < Take.CurveNames.Num(); ++c) { Track(FName(*Take.CurveNames[c]))[f] = Take.Face[f].Weights[c]; } }
		}
		if (bHead)
		{
			// Same curves Epic's own MetaHuman performance export writes.
			TArray<float>& Switch = Track(TEXT("HeadControlSwitch"));
			TArray<float> P, Y, R;
			for (int32 f = 0; f < Num; ++f) { Switch[f] = 1.f; const FRotator& H = Take.Face[f].Head; P.Add(MangoMotion::HeadPitchCurve(H)); Y.Add(MangoMotion::HeadYawCurve(H)); R.Add(MangoMotion::HeadRollCurve(H)); }
			Curves.Add(TEXT("HeadPitch"), P); Curves.Add(TEXT("HeadYaw"), Y); Curves.Add(TEXT("HeadRoll"), R);
		}
		for (const auto& C : Curves) { AddCurve(Controller, C.Key, C.Value, Take.Fps); }
	}

	FGuid FindOrBind(ULevelSequence* Sequence, AActor* Actor, USkeletalMeshComponent* Component)
	{
		UMovieScene* Scene = Sequence->GetMovieScene();
		auto Bind = [&](UObject* Object, UObject* Context, const FString& Label, const FGuid& Parent)
		{
			for (int32 i = 0; i < Scene->GetPossessableCount(); ++i)
			{
				const FMovieScenePossessable& P = Scene->GetPossessable(i);
				if (P.GetName() == Label && P.GetParent() == Parent) { return P.GetGuid(); }
			}
			const FGuid Guid = Scene->AddPossessable(Label, Object->GetClass());
			if (Parent.IsValid()) { Scene->FindPossessable(Guid)->SetParent(Parent, Scene); }
			Sequence->BindPossessableObject(Guid, *Object, Context);
			return Guid;
		};
		const FGuid ActorGuid = Bind(Actor, Actor->GetWorld(), Actor->GetActorLabel(), FGuid());
		return Bind(Component, Actor, Component->GetName(), ActorGuid);
	}

	bool SetLayer(ULevelSequence* Sequence, AActor* Actor, USkeletalMeshComponent* Component, UAnimSequence* Anim, float Offset, bool bSetsLength)
	{
		if (!Sequence || !Actor || !Component || !Anim) { UE_LOG(LogMangoMotion, Error, TEXT("Layer needs a sequence, an actor with the right mesh component, and an animation")); return false; }
		Sequence->Modify();
		UMovieScene* Scene = Sequence->GetMovieScene();
		Scene->Modify();
		const FGuid Guid = FindOrBind(Sequence, Actor, Component);
		UMovieSceneSkeletalAnimationTrack* Track = Scene->FindTrack<UMovieSceneSkeletalAnimationTrack>(Guid);
		if (!Track) { Track = Scene->AddTrack<UMovieSceneSkeletalAnimationTrack>(Guid); }
		Track->Modify();
		Track->RemoveAllAnimationData();
		const FFrameRate Tick = Scene->GetTickResolution();
		const FFrameNumber Start = Tick.AsFrameNumber(Offset), End = Tick.AsFrameNumber(Offset + Anim->GetPlayLength());
		UMovieSceneSkeletalAnimationSection* Section = Cast<UMovieSceneSkeletalAnimationSection>(Track->AddNewAnimation(Start, Anim));
		// Epic's MetaHuman Blueprints run an anim class on the face, which would otherwise win from Sequencer.
		if (Section) { Section->Params.bForceCustomMode = true; }
		// The body defines the scene length; a longer face take must not leave the body without animation.
		if (bSetsLength || Scene->GetPlaybackRange().Size<FFrameNumber>() <= 1) { Scene->SetPlaybackRange(0, FMath::Max(1, End.Value)); }
		Scene->SetWorkingRange(-0.5, Tick.AsSeconds(Scene->GetPlaybackRange().GetUpperBoundValue()) + 0.5);
		Scene->SetViewRange(-0.5, Tick.AsSeconds(Scene->GetPlaybackRange().GetUpperBoundValue()) + 0.5);
		Sequence->MarkPackageDirty();
		return true;
	}

	USkeletalMeshComponent* FindComponent(AActor* Actor, FName Name)
	{
		if (!Actor) { return nullptr; }
		TInlineComponentArray<USkeletalMeshComponent*> Components(Actor);
		for (USkeletalMeshComponent* C : Components) { if (C->GetFName() == Name) { return C; } }
		return nullptr;
	}
}

UAnimSequence* UMangoMotionEditorLibrary::ImportTake(const FString& TakeFile, USkeletalMesh* Mesh, const FString& PackageFolder, const FString& AssetName, bool bRootMotion, bool bHeadRotation)
{
	if (!Mesh || !Mesh->GetSkeleton()) { UE_LOG(LogMangoMotion, Error, TEXT("ImportTake needs a skeletal mesh with a skeleton")); return nullptr; }
	FMangoMotionTake Take; FString Error;
	if (!FMangoMotionTake::Load(TakeFile, Take, Error)) { UE_LOG(LogMangoMotion, Error, TEXT("%s"), *Error); return nullptr; }
	const bool bBody = Take.Kind == FMangoMotionTake::EKind::Body;
	FMangoMotionSolver Solver;
	if (bBody && !Solver.Init(Mesh->GetRefSkeleton(), Error)) { UE_LOG(LogMangoMotion, Error, TEXT("%s"), *Error); return nullptr; }
	if (bBody && !FMangoMotionCalibration::Measure(Take.Body).IsValid()) { UE_LOG(LogMangoMotion, Error, TEXT("No valid body frames in %s"), *TakeFile); return nullptr; }

	bool bCreated = false;
	UAnimSequence* Anim = FindOrCreateAsset<UAnimSequence>(PackageFolder, AssetName, bCreated);
	if (!Anim) { return nullptr; }
	Anim->Modify();
	Anim->SetSkeleton(Mesh->GetSkeleton());
	Anim->SetPreviewMesh(Mesh);
	IAnimationDataController& Controller = Anim->GetController();
	{
		IAnimationDataController::FScopedBracket Bracket(Controller, LOCTEXT("Bake", "Bake Mango Motion take"), false);
		if (bCreated) { Controller.InitializeModel(); }
		Controller.RemoveAllBoneTracks(false);
		Controller.RemoveAllCurvesOfType(ERawCurveTrackTypes::RCT_Float, false);
		const int32 Num = bBody ? Take.Body.Num() : Take.Face.Num();
		const FFrameRate Rate = FMath::IsNearlyEqual(Take.Fps, FMath::RoundToDouble(Take.Fps), 1e-4) ? FFrameRate(FMath::RoundToInt(Take.Fps), 1) : FFrameRate(FMath::RoundToInt(Take.Fps * 1001.0), 1001);
		Controller.SetFrameRate(Rate, false);
		Controller.SetNumberOfFrames(Num - 1, false);
		if (bBody) { BakeBody(Controller, Take, Solver, bRootMotion, Mesh->GetPostProcessAnimBlueprint() != nullptr); }
		else { BakeFace(Controller, Take, Mesh->GetRefSkeleton().FindBoneIndex(TEXT("FACIAL_C_FacialRoot")) != INDEX_NONE, bHeadRotation); }
		Controller.NotifyPopulated();
	}
	Anim->bEnableRootMotion = bBody && bRootMotion;
	FString Source = FPaths::ConvertRelativePathToFull(TakeFile);
	FPaths::MakePathRelativeTo(Source, *FPaths::ConvertRelativePathToFull(FPaths::ProjectDir()));
	Anim->GetPackage()->GetMetaData().SetValue(Anim, TakeTag, *Source);
	Anim->PostEditChange();
	Anim->MarkPackageDirty();
	if (bCreated) { FAssetRegistryModule::AssetCreated(Anim); }
	UE_LOG(LogMangoMotion, Display, TEXT("Baked %s (%.2f s) into %s"), *TakeFile, Anim->GetPlayLength(), *Anim->GetPathName());
	return Anim;
}

USkeletalMeshComponent* UMangoMotionEditorLibrary::FindBodyComponent(AActor* Actor)
{
	if (USkeletalMeshComponent* Body = FindComponent(Actor, TEXT("Body"))) { return Body; }
	return Actor ? Actor->FindComponentByClass<USkeletalMeshComponent>() : nullptr;
}

USkeletalMeshComponent* UMangoMotionEditorLibrary::FindFaceComponent(AActor* Actor) { return FindComponent(Actor, TEXT("Face")); }

bool UMangoMotionEditorLibrary::SetFaceLayer(ULevelSequence* Sequence, AActor* Actor, UAnimSequence* FaceAnim, float OffsetSeconds) { return SetLayer(Sequence, Actor, FindFaceComponent(Actor), FaceAnim, OffsetSeconds, false); }
bool UMangoMotionEditorLibrary::SetBodyLayer(ULevelSequence* Sequence, AActor* Actor, UAnimSequence* BodyAnim, float OffsetSeconds) { return SetLayer(Sequence, Actor, FindBodyComponent(Actor), BodyAnim, OffsetSeconds, true); }

ULevelSequence* UMangoMotionEditorLibrary::BuildCutscene(const FString& PackageFolder, const FString& AssetName, AActor* Actor, UAnimSequence* BodyAnim, UAnimSequence* FaceAnim)
{
	if (!Actor || !BodyAnim) { UE_LOG(LogMangoMotion, Error, TEXT("BuildCutscene needs an actor and a body animation")); return nullptr; }
	bool bCreated = false;
	ULevelSequence* Sequence = FindOrCreateAsset<ULevelSequence>(PackageFolder, AssetName, bCreated);
	if (!Sequence) { return nullptr; }
	if (bCreated)
	{
		Sequence->Initialize();
		Sequence->GetMovieScene()->SetDisplayRate(FFrameRate(30, 1));
		Sequence->GetMovieScene()->SetPlaybackRange(0, 1);
		FAssetRegistryModule::AssetCreated(Sequence);
	}
	if (!SetBodyLayer(Sequence, Actor, BodyAnim) || (FaceAnim && !SetFaceLayer(Sequence, Actor, FaceAnim))) { return nullptr; }
	return Sequence;
}

bool UMangoMotionEditorLibrary::SaveAsset(UObject* Asset)
{
	if (!Asset || !Asset->IsAsset() || Asset->GetPackage() == GetTransientPackage()) { return false; }
	const bool bOk = UEditorLoadingAndSavingUtils::SavePackages({ Asset->GetPackage() }, false);
	if (!bOk) { UE_LOG(LogMangoMotion, Error, TEXT("Could not save %s. Is the file read-only?"), *Asset->GetPathName()); }
	return bOk;
}

FString UMangoMotionEditorLibrary::FindTakeFile(UAnimSequence* Anim)
{
	if (!Anim) { return FString(); }
	const FString Source = Anim->GetPackage()->GetMetaData().GetValue(Anim, TakeTag);
	if (Source.IsEmpty()) { return FString(); }
	const FString Path = FPaths::ConvertRelativePathToFull(FPaths::ProjectDir(), Source);
	if (FPaths::FileExists(Path)) { return Path; }
	// The project may have moved to another PC, together with its takes.
	const FString Here = UMangoMotionTrackerSubsystem::GetTakesDirectory() / FPaths::GetCleanFilename(Source);
	return FPaths::FileExists(Here) ? Here : FString();
}

namespace
{
	/** Epic's MetaHuman body rolls the forearms at run time. Other software cannot, so write that roll into the animation. */
	void AddForearmTwist(UAnimSequence* Anim, const FReferenceSkeleton& Ref)
	{
		IAnimationDataController& Controller = Anim->GetController();
		const IAnimationDataModel* Model = Anim->GetDataModel();
		for (const TCHAR* Side : { TEXT("_l"), TEXT("_r") })
		{
			const int32 Hand = Ref.FindBoneIndex(FName(FString(TEXT("hand")) + Side)), Lower = Ref.FindBoneIndex(FName(FString(TEXT("lowerarm")) + Side));
			if (Hand == INDEX_NONE || Lower == INDEX_NONE || Ref.GetParentIndex(Hand) != Lower || !Model->IsValidBoneTrackName(Ref.GetBoneName(Hand))) { continue; }
			const FTransform HandRef = Ref.GetRefBonePose()[Hand];
			const FVector Axis = HandRef.GetLocation().GetSafeNormal();
			const double Length = FMath::Max(HandRef.GetLocation().Size(), 1.0);
			TArray<FTransform> HandKeys;
			Model->GetBoneTrackTransforms(Ref.GetBoneName(Hand), HandKeys);
			for (int32 B = 0; B < Ref.GetRawBoneNum(); ++B)
			{
				const FName Name = Ref.GetBoneName(B);
				if (Ref.GetParentIndex(B) != Lower || !Name.ToString().Contains(TEXT("lowerarm_twist_")) || Model->IsValidBoneTrackName(Name)) { continue; }
				const FTransform Rest = Ref.GetRefBonePose()[B];
				const double Along = FMath::Clamp((Rest.GetLocation() | Axis) / Length, 0.0, 1.0);
				TArray<FVector> Pos, Scale; TArray<FQuat> Rot;
				for (const FTransform& Key : HandKeys)
				{
					FQuat Swing, Twist;
					(Key.GetRotation() * HandRef.GetRotation().Inverse()).ToSwingTwist(Axis, Swing, Twist);
					Twist.EnforceShortestArcWith(FQuat::Identity);
					Pos.Add(Rest.GetLocation()); Scale.Add(FVector::OneVector);
					Rot.Add(FQuat::Slerp(FQuat::Identity, Twist, Along) * Rest.GetRotation());
				}
				Controller.AddBoneCurve(Name, false);
				Controller.SetBoneTrackKeys(Name, Pos, Rot, Scale, false);
			}
		}
	}
}

bool UMangoMotionEditorLibrary::ExportFbx(UAnimSequence* Anim, const FString& FilePath, bool bWithMesh)
{
	USkeleton* Skeleton = Anim ? Anim->GetSkeleton() : nullptr;
	USkeletalMesh* Mesh = Skeleton ? Skeleton->GetAssetPreviewMesh(Anim) : nullptr;
	if (!Mesh) { UE_LOG(LogMangoMotion, Error, TEXT("FBX export needs an animation with a skeletal mesh")); return false; }
	if (FPaths::GetExtension(FilePath).ToLower() != TEXT("fbx")) { UE_LOG(LogMangoMotion, Error, TEXT("The export file must end in .fbx: %s"), *FilePath); return false; }
	const FString File = FPaths::ConvertRelativePathToFull(FilePath);
	if (!IFileManager::Get().MakeDirectory(*FPaths::GetPath(File), true)) { UE_LOG(LogMangoMotion, Error, TEXT("Cannot create the folder of %s"), *File); return false; }

	// Work on a copy: the asset in the project stays as it is.
	UAnimSequence* Copy = DuplicateObject<UAnimSequence>(Anim, GetTransientPackage(), MakeUniqueObjectName(GetTransientPackage(), UAnimSequence::StaticClass(), Anim->GetFName()));
	Copy->SetPreviewMesh(Mesh);
	const bool bFace = Copy->GetDataModel()->GetNumBoneTracks() == 0;
	IAnimationDataController& Controller = Copy->GetController();
	if (bFace)
	{
		// Other software knows the ARKit names, not MetaHuman's rig controls.
		FMangoMotionTake Take; FString Error;
		const FString TakeFile = FindTakeFile(Anim);
		if (!TakeFile.IsEmpty() && FMangoMotionTake::Load(TakeFile, Take, Error) && Take.Kind == FMangoMotionTake::EKind::Face)
		{
			IAnimationDataController::FScopedBracket Bracket(Controller, LOCTEXT("ExportFace", "Export face"), false);
			Controller.RemoveAllCurvesOfType(ERawCurveTrackTypes::RCT_Float, false);
			BakeFace(Controller, Take, false, false);
		}
		else { UE_LOG(LogMangoMotion, Warning, TEXT("The take file of %s is gone, exporting its MetaHuman curves instead of ARKit ones"), *Anim->GetName()); }
		// The exporter only writes curves its skeleton lists. Use a copy, the project's skeleton must not change.
		Skeleton = DuplicateObject<USkeleton>(Skeleton, GetTransientPackage());
		TArray<FName> Old;
		Skeleton->GetCurveMetaDataNames(Old);
		Skeleton->RemoveCurveMetaData(Old);
		for (const FFloatCurve& C : Copy->GetDataModel()->GetFloatCurves()) { Skeleton->AddCurveMetaData(C.GetName(), false); }
		Copy->SetSkeleton(Skeleton);
		// Bones are all the exporter needs from the mesh, and it must belong to that skeleton.
		USkeletalMesh* Bones = NewObject<USkeletalMesh>(GetTransientPackage());
		Bones->SetRefSkeleton(Mesh->GetRefSkeleton());
		Bones->SetSkeleton(Skeleton);
		Copy->SetPreviewMesh(Bones);
		bWithMesh = false;
	}
	else
	{
		IAnimationDataController::FScopedBracket Bracket(Controller, LOCTEXT("ExportBody", "Export body"), false);
		AddForearmTwist(Copy, Mesh->GetRefSkeleton());
	}

	UFbxExportOption* Options = NewObject<UFbxExportOption>();
	Options->FbxExportCompatibility = EFbxExportCompatibility::FBX_2018;
	Options->bASCII = false;				// Blender cannot read text FBX
	Options->bForceFrontXAxis = false;
	Options->VertexColor = false;
	Options->LevelOfDetail = false;			// LOD groups become extra meshes in Blender
	Options->Collision = false;
	Options->bExportMorphTargets = false;
	Options->bExportPreviewMesh = bWithMesh;
	Options->MapSkeletalMotionToRoot = false;
	Options->bExportSourceMesh = false;
	Options->bExportLocalTime = true;
	Options->BakeMaterialInputs = EFbxMaterialBakeMode::Disabled;

	IFileManager::Get().Delete(*File, false, true, true);
	UAssetExportTask* Task = NewObject<UAssetExportTask>();
	TStrongObjectPtr<UAssetExportTask> KeepTask(Task);
	Task->Object = Copy;
	Task->Exporter = NewObject<UAnimSequenceExporterFBX>();
	Task->Filename = File;
	Task->Options = Options;
	Task->bReplaceIdentical = true;
	Task->bPrompt = false;
	Task->bAutomated = true;
	const bool bOk = UExporter::RunAssetExportTask(Task) && IFileManager::Get().FileSize(*File) > 0;
	if (bOk) { UE_LOG(LogMangoMotion, Display, TEXT("Exported %s"), *File); }
	else { UE_LOG(LogMangoMotion, Error, TEXT("Could not write %s"), *File); }
	return bOk;
}

bool UMangoMotionEditorLibrary::EnsureLiveLinkSource()
{
	IModularFeatures& Features = IModularFeatures::Get();
	if (!Features.IsModularFeatureAvailable(ILiveLinkClient::ModularFeatureName)) { return false; }
	ILiveLinkClient& Client = Features.GetModularFeature<ILiveLinkClient>(ILiveLinkClient::ModularFeatureName);
	const FString Type = TEXT("Mango Motion video/webcam");
	for (const FGuid& Guid : Client.GetSources()) { if (Client.GetSourceType(Guid).ToString() == Type) { return true; } }
	return Client.AddSource(MakeShared<FMangoMotionLiveLinkSource>(GetDefault<UMangoMotionSettings>()->LivePort)).IsValid();
}
#undef LOCTEXT_NAMESPACE
