// Copyright 2026 Leon Boussen. All Rights Reserved.
#pragma once

#include "CoreMinimal.h"

/** Mirrors docs/PROTOCOL.md. Joint order is fixed by the tracker. */
namespace MangoMotion
{
	enum EJoint : int32
	{
		Nose = 0, LeftEye = 2, RightEye = 5, LeftEar = 7, RightEar = 8, MouthLeft = 9, MouthRight = 10,
		LeftShoulder = 11, RightShoulder = 12, LeftElbow = 13, RightElbow = 14, LeftWrist = 15, RightWrist = 16,
		LeftPinky = 17, RightPinky = 18, LeftIndex = 19, RightIndex = 20, LeftThumb = 21, RightThumb = 22,
		LeftHip = 23, RightHip = 24, LeftKnee = 25, RightKnee = 26, LeftAnkle = 27, RightAnkle = 28,
		LeftHeel = 29, RightHeel = 30, LeftToe = 31, RightToe = 32,
		LeftHand = 33, RightHand = 54, NumJoints = 75
	};
	constexpr int32 NumPoseJoints = 33;
	constexpr int32 NumFaceCurves = 52;

	/** ARKit names in lowerCamelCase, as the tracker writes them live. */
	MANGOMOTION_API const TArray<FString>& FaceCurveNames();

	/** Head rotation as the MetaHuman Head* curves. Their names do not match their axes; signs were measured on a rigged MetaHuman. */
	inline float HeadYawCurve(const FRotator& R) { return -(float)R.Pitch; }
	inline float HeadPitchCurve(const FRotator& R) { return (float)R.Roll; }
	inline float HeadRollCurve(const FRotator& R) { return -(float)R.Yaw; }

	/** MetaHuman control curves for 52 ARKit weights given in Names order. Always returns the full control list, clamped 0..1. */
	MANGOMOTION_API void ArkitToMetaHuman(TConstArrayView<FString> Names, TConstArrayView<float> Weights, TMap<FName, float>& Out);
}

struct MANGOMOTION_API FMangoMotionBodyFrame
{
	double Time = 0.0;
	bool bValid = false;
	TArray<FVector> Positions;		// NumJoints, Unreal space, cm
	TArray<float> Confidence;		// NumJoints
};

struct MANGOMOTION_API FMangoMotionFaceFrame
{
	double Time = 0.0;
	bool bValid = false;
	TArray<float> Weights;			// NumFaceCurves
	FRotator Head = FRotator::ZeroRotator;
};

struct MANGOMOTION_API FMangoMotionTake
{
	enum class EKind : uint8 { Body, Face };
	EKind Kind = EKind::Body;
	double Fps = 30.0;
	TArray<FString> CurveNames;
	TArray<FMangoMotionBodyFrame> Body;
	TArray<FMangoMotionFaceFrame> Face;

	/** Loads and validates a *.vmtake.json file. */
	static bool Load(const FString& Path, FMangoMotionTake& Out, FString& OutError);
	static bool ParseBody(const TSharedPtr<class FJsonObject>& Obj, FMangoMotionBodyFrame& Out);
	static bool ParseFace(const TSharedPtr<class FJsonObject>& Obj, FMangoMotionFaceFrame& Out);
};
