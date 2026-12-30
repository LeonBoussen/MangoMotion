// Copyright 2026 Leon Boussen. All Rights Reserved.
#include "MangoMotionPerformer.h"
#include "MangoMotionLiveLinkSource.h"
#include "MangoMotionSettings.h"
#include "Animation/AnimInstance.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/SkeletalMesh.h"
#include "Engine/World.h"
#include "LiveLinkInstance.h"

AMangoMotionPerformer::AMangoMotionPerformer()
{
	PrimaryActorTick.bCanEverTick = true;
	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	Body = CreateDefaultSubobject<USkeletalMeshComponent>(TEXT("Body"));
	Body->SetupAttachment(RootComponent);
	Body->SetRelativeRotation(FRotator(0, -90, 0));		// Epic meshes face +Y, actors face +X
	Face = CreateDefaultSubobject<USkeletalMeshComponent>(TEXT("Face"));
	Face->SetupAttachment(Body);
	Face->AddTickPrerequisiteComponent(Body);			// the face copies the body pose
	for (USkeletalMeshComponent* C : { Body.Get(), Face.Get() })
	{
		C->VisibilityBasedAnimTickOption = EVisibilityBasedAnimTickOption::AlwaysTickPoseAndRefreshBones;
	}
	BodyMesh = GetDefault<UMangoMotionSettings>()->DefaultBodyMesh;
	FaceMesh = GetDefault<UMangoMotionSettings>()->DefaultFaceMesh;
	FacePostProcess = FSoftObjectPath(TEXT("/MetaHumanCharacter/Face/ABP_Face_PostProcess.ABP_Face_PostProcess_C"));
}

void AMangoMotionPerformer::OnConstruction(const FTransform& Transform) { Super::OnConstruction(Transform); Refresh(); }
void AMangoMotionPerformer::PostRegisterAllComponents() { Super::PostRegisterAllComponents(); if (!IsTemplate()) { Refresh(); } }
void AMangoMotionPerformer::SetLivePreview(bool bEnabled) { bLivePreview = bEnabled; Refresh(); }

void AMangoMotionPerformer::RefreshPose()
{
	RefreshComponent(Body);
	RefreshComponent(Face);
}

void AMangoMotionPerformer::RefreshComponent(USkeletalMeshComponent* C)
{
	if (!C->GetSkeletalMeshAsset()) { return; }
	C->TickAnimation(0.f, false);
	C->RefreshBoneTransforms();
	C->UpdateComponentToWorld();
	C->FinalizeBoneTransform();
	C->MarkRenderTransformDirty();
	C->MarkRenderDynamicDataDirty();
}

void AMangoMotionPerformer::OnBodyPosed()
{
	// Sequencer can pose the face before the body, and the level does not tick again while another window has focus.
	const UWorld* World = GetWorld();
	if (bFollowingBody || !World || World->IsGameWorld() || !Face->IsRegistered()) { return; }
	TGuardValue<bool> Guard(bFollowingBody, true);
	RefreshComponent(Face);
}

void AMangoMotionPerformer::Refresh()
{
	USkeletalMesh* NewBody = BodyMesh.LoadSynchronous();
	USkeletalMesh* NewFace = FaceMesh.LoadSynchronous();
	if (Body->GetSkeletalMeshAsset() != NewBody) { Body->SetSkeletalMeshAsset(NewBody); }
	if (Face->GetSkeletalMeshAsset() != NewFace) { Face->SetSkeletalMeshAsset(NewFace); }
	Face->SetOverridePostProcessAnimBP(NewFace ? FacePostProcess.LoadSynchronous() : nullptr);

	if (!BodyPosedHandle.IsValid())
	{
		BodyPosedHandle = Body->RegisterOnBoneTransformsFinalizedDelegate(FOnBoneTransformsFinalizedMultiCast::FDelegate::CreateUObject(this, &AMangoMotionPerformer::OnBodyPosed));
	}
	UpdateDrive();
}

void AMangoMotionPerformer::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	// Meshes load asynchronously, so the first attempt can come too early.
	if (bLivePreview) { UpdateDrive(); }
}

void AMangoMotionPerformer::UpdateDrive()
{
#if WITH_EDITOR
	// Without this Sequencer and live preview do not move the mesh in the editor. Only sticks on registered components.
	Body->SetUpdateAnimationInEditor(true);
	Face->SetUpdateAnimationInEditor(true);
#endif

	auto Drive = [this](USkeletalMeshComponent* C, FName Subject)
	{
		const bool bIsLive = Cast<ULiveLinkInstance>(C->GetAnimInstance()) != nullptr;
		if (bLivePreview && !bIsLive) { C->SetAnimInstanceClass(ULiveLinkInstance::StaticClass()); }
		else if (!bLivePreview && bIsLive) { C->SetAnimInstanceClass(nullptr); }
		if (ULiveLinkInstance* Live = Cast<ULiveLinkInstance>(C->GetAnimInstance())) { Live->SetSubject(FLiveLinkSubjectName(Subject)); }
	};
	if (Body->GetSkeletalMeshAsset()) { Drive(Body, FMangoMotionLiveLinkSource::BodySubject); }
	if (Face->GetSkeletalMeshAsset()) { Drive(Face, FMangoMotionLiveLinkSource::FaceSubject); }
}
