// Copyright 2026 Leon Boussen. All Rights Reserved.
#pragma once

#include "CoreMinimal.h"
#include "MangoMotionTypes.h"

struct FReferenceSkeleton;

/** Performer proportions, measured over a take or over the first live frames. */
struct MANGOMOTION_API FMangoMotionCalibration
{
	double LegLength = 0.0;		// hip-knee-ankle, cm
	double AnkleHeight = 0.0;	// ankle above the floor when standing, cm
	bool IsValid() const { return LegLength > 1.0; }
	static FMangoMotionCalibration Measure(TConstArrayView<FMangoMotionBodyFrame> Frames);
};

/**
 * Turns 75 joint positions into local bone transforms for any skeleton with Epic bone names
 * (Manny/Quinn, MetaHuman). Works relative to the reference pose, so A-pose and T-pose both work,
 * and is stateless per frame, so baking and live streaming give the same result.
 */
class MANGOMOTION_API FMangoMotionSolver
{
public:
	bool Init(const FReferenceSkeleton& RefSkeleton, FString& OutError);
	bool IsValid() const { return Pelvis != INDEX_NONE; }

	/** OutLocal has one transform per bone. With bRootMotion the root bone carries the horizontal travel. */
	void Solve(const FMangoMotionBodyFrame& Frame, const FMangoMotionCalibration& Cal, bool bRootMotion, TArray<FTransform>& OutLocal) const;

	const TArray<FName>& GetBoneNames() const { return Names; }
	const TArray<int32>& GetParents() const { return Parents; }
	const TArray<FTransform>& GetRefLocal() const { return RefLocal; }
	const TArray<FTransform>& GetRefGlobal() const { return RefGlobal; }
	/** Bones the solver writes; the rest stay in reference pose. */
	const TArray<int32>& GetDrivenBones() const { return Driven; }
	int32 FindBone(const TCHAR* Name) const;
	void ToGlobal(const TArray<FTransform>& Local, TArray<FTransform>& OutGlobal) const;

private:
	struct FSide
	{
		int32 Clavicle, UpperArm, LowerArm, Hand, Thigh, Calf, Foot;
		int32 Fingers[5][3];			// thumb..pinky
		TArray<int32> ForearmTwist;
		FQuat ArmRefU, ArmRefL, LegRefU, LegRefL, HandRef, FootRef;
		FVector ArmRefNormal;
		FQuat FingerRef[5][3];
	};
	FVector RefPos(int32 Bone) const { return RefGlobal[Bone].GetLocation(); }

	TArray<FName> Names;
	TArray<int32> Parents, Driven, SpineChain, NeckChain;
	TArray<FTransform> RefLocal, RefGlobal;
	FSide Sides[2];						// left, right
	int32 Pelvis = INDEX_NONE, Head = INDEX_NONE;
	FVector Facing = FVector::RightVector, RightAxis = FVector::ForwardVector;
	FQuat TakeToComponent = FQuat::Identity, PelvisRef, ChestRef, HeadRef;
	double LegLength = 0.0;
};
