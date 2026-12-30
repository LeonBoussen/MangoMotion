// Copyright 2026 Leon Boussen. All Rights Reserved.
#include "MangoMotionTypes.h"
#include "Dom/JsonObject.h"
#include "Interfaces/IPluginManager.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

const TArray<FString>& MangoMotion::FaceCurveNames()
{
	static const TArray<FString> Names = {
		TEXT("browDownLeft"), TEXT("browDownRight"), TEXT("browInnerUp"), TEXT("browOuterUpLeft"), TEXT("browOuterUpRight"),
		TEXT("cheekPuff"), TEXT("cheekSquintLeft"), TEXT("cheekSquintRight"), TEXT("eyeBlinkLeft"), TEXT("eyeBlinkRight"),
		TEXT("eyeLookDownLeft"), TEXT("eyeLookDownRight"), TEXT("eyeLookInLeft"), TEXT("eyeLookInRight"), TEXT("eyeLookOutLeft"),
		TEXT("eyeLookOutRight"), TEXT("eyeLookUpLeft"), TEXT("eyeLookUpRight"), TEXT("eyeSquintLeft"), TEXT("eyeSquintRight"),
		TEXT("eyeWideLeft"), TEXT("eyeWideRight"), TEXT("jawForward"), TEXT("jawLeft"), TEXT("jawOpen"), TEXT("jawRight"),
		TEXT("mouthClose"), TEXT("mouthDimpleLeft"), TEXT("mouthDimpleRight"), TEXT("mouthFrownLeft"), TEXT("mouthFrownRight"),
		TEXT("mouthFunnel"), TEXT("mouthLeft"), TEXT("mouthLowerDownLeft"), TEXT("mouthLowerDownRight"), TEXT("mouthPressLeft"),
		TEXT("mouthPressRight"), TEXT("mouthPucker"), TEXT("mouthRight"), TEXT("mouthRollLower"), TEXT("mouthRollUpper"),
		TEXT("mouthShrugLower"), TEXT("mouthShrugUpper"), TEXT("mouthSmileLeft"), TEXT("mouthSmileRight"), TEXT("mouthStretchLeft"),
		TEXT("mouthStretchRight"), TEXT("mouthUpperUpLeft"), TEXT("mouthUpperUpRight"), TEXT("noseSneerLeft"), TEXT("noseSneerRight"),
		TEXT("tongueOut") };
	return Names;
}

namespace
{
	/** ARKit curve (lowercase) -> MetaHuman control curves. */
	const TMap<FString, TArray<TPair<FName, float>>>& ArkitToCtrl()
	{
		static TMap<FString, TArray<TPair<FName, float>>> Map;
		if (Map.IsEmpty())
		{
			FString Text; TSharedPtr<FJsonObject> Root;
			const FString Path = IPluginManager::Get().FindPlugin(TEXT("MangoMotion"))->GetBaseDir() / TEXT("Resources/arkit_to_ctrl.json");
			if (FFileHelper::LoadFileToString(Text, *Path) && FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), Root) && Root.IsValid())
			{
				for (const auto& Pose : Root->Values)
				{
					const TSharedPtr<FJsonObject>* Curves = nullptr;
					if (!Pose.Value->TryGetObject(Curves)) { continue; }
					auto& Out = Map.Add(FString(Pose.Key).ToLower());
					for (const auto& C : (*Curves)->Values) { double W = 0; if (C.Value->TryGetNumber(W)) { Out.Emplace(FName(*FString(C.Key)), (float)W); } }
				}
			}
			else { UE_LOG(LogTemp, Error, TEXT("Cannot read %s"), *Path); }
		}
		return Map;
	}

}

void MangoMotion::ArkitToMetaHuman(TConstArrayView<FString> Names, TConstArrayView<float> Weights, TMap<FName, float>& Out)
{
	Out.Reset();
	for (const auto& Pose : ArkitToCtrl()) for (const auto& C : Pose.Value) { Out.Add(C.Key, 0.f); }
	const int32 Jaw = Names.IndexOfByKey(FString(TEXT("jawOpen")));
	for (int32 i = 0; i < Names.Num() && i < Weights.Num(); ++i)
	{
		// ARKit's mouthClose is relative to the open jaw, MetaHuman's lips-together is a 0..1 seal.
		const bool bMouthClose = Names[i].Equals(TEXT("mouthClose"), ESearchCase::IgnoreCase);
		const float W = !bMouthClose ? Weights[i] : Weights.IsValidIndex(Jaw) && Weights[Jaw] > 0.02f ? FMath::Clamp(Weights[i] / Weights[Jaw], 0.f, 1.f) : 0.f;
		if (const auto* Targets = ArkitToCtrl().Find(Names[i].ToLower())) { for (const auto& T : *Targets) { Out[T.Key] += W * T.Value; } }
	}
	for (auto& C : Out) { C.Value = FMath::Clamp(C.Value, 0.f, 1.f); }
}

namespace
{
	bool ReadFloats(const TSharedPtr<FJsonObject>& Obj, const TCHAR* Field, int32 Expected, TArray<double>& Out)
	{
		const TArray<TSharedPtr<FJsonValue>>* Values = nullptr;
		if (!Obj->TryGetArrayField(Field, Values) || Values->Num() != Expected) { return false; }
		Out.Reset(Expected);
		for (const TSharedPtr<FJsonValue>& V : *Values)
		{
			double D = 0.0;
			if (!V.IsValid() || !V->TryGetNumber(D) || !FMath::IsFinite(D)) { return false; }
			Out.Add(D);
		}
		return true;
	}
}

bool FMangoMotionTake::ParseBody(const TSharedPtr<FJsonObject>& Obj, FMangoMotionBodyFrame& Out)
{
	TArray<double> P, C;
	if (!ReadFloats(Obj, TEXT("p"), MangoMotion::NumJoints * 3, P) || !ReadFloats(Obj, TEXT("c"), MangoMotion::NumJoints, C)) { return false; }
	Obj->TryGetNumberField(TEXT("t"), Out.Time);
	Obj->TryGetBoolField(TEXT("valid"), Out.bValid);
	Out.Positions.SetNum(MangoMotion::NumJoints);
	Out.Confidence.SetNum(MangoMotion::NumJoints);
	for (int32 i = 0; i < MangoMotion::NumJoints; ++i)
	{
		Out.Positions[i] = FVector(P[i * 3], P[i * 3 + 1], P[i * 3 + 2]);
		Out.Confidence[i] = (float)C[i];
	}
	return true;
}

bool FMangoMotionTake::ParseFace(const TSharedPtr<FJsonObject>& Obj, FMangoMotionFaceFrame& Out)
{
	TArray<double> W, H;
	if (!ReadFloats(Obj, TEXT("w"), MangoMotion::NumFaceCurves, W) || !ReadFloats(Obj, TEXT("head"), 3, H)) { return false; }
	Obj->TryGetNumberField(TEXT("t"), Out.Time);
	Obj->TryGetBoolField(TEXT("valid"), Out.bValid);
	Out.Weights.Reset();
	for (double D : W) { Out.Weights.Add(FMath::Clamp((float)D, 0.f, 1.f)); }
	Out.Head = FRotator(H[0], H[1], H[2]);
	return true;
}

bool FMangoMotionTake::Load(const FString& Path, FMangoMotionTake& Out, FString& OutError)
{
	FString Text;
	if (!FFileHelper::LoadFileToString(Text, *Path)) { OutError = FString::Printf(TEXT("Cannot read %s"), *Path); return false; }
	TSharedPtr<FJsonObject> Root;
	if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), Root) || !Root.IsValid())
	{
		OutError = FString::Printf(TEXT("%s is not valid JSON"), *Path); return false;
	}
	int32 Version = 0;
	Root->TryGetNumberField(TEXT("version"), Version);
	if (Version != 1) { OutError = FString::Printf(TEXT("Unsupported take version %d"), Version); return false; }
	FString Kind;
	Root->TryGetStringField(TEXT("kind"), Kind);
	if (Kind != TEXT("body") && Kind != TEXT("face")) { OutError = FString::Printf(TEXT("Unknown take kind '%s'"), *Kind); return false; }
	Out = FMangoMotionTake();
	Out.Kind = Kind == TEXT("body") ? EKind::Body : EKind::Face;
	if (!Root->TryGetNumberField(TEXT("fps"), Out.Fps) || Out.Fps < 1.0 || Out.Fps > 480.0) { OutError = TEXT("Invalid fps"); return false; }
	if (Out.Kind == EKind::Face && (!Root->TryGetStringArrayField(TEXT("curves"), Out.CurveNames) || Out.CurveNames.Num() != MangoMotion::NumFaceCurves))
	{
		OutError = TEXT("Face take must list 52 curves"); return false;
	}
	const TArray<TSharedPtr<FJsonValue>>* Frames = nullptr;
	if (!Root->TryGetArrayField(TEXT("frames"), Frames) || Frames->Num() < 2) { OutError = TEXT("Take needs at least two frames"); return false; }
	for (int32 i = 0; i < Frames->Num(); ++i)
	{
		const TSharedPtr<FJsonObject>* Obj = nullptr;
		bool bOk = (*Frames)[i]->TryGetObject(Obj);
		if (bOk && Out.Kind == EKind::Body) { bOk = ParseBody(*Obj, Out.Body.AddDefaulted_GetRef()); }
		else if (bOk) { bOk = ParseFace(*Obj, Out.Face.AddDefaulted_GetRef()); }
		if (!bOk) { OutError = FString::Printf(TEXT("Frame %d is malformed"), i); return false; }
	}
	return true;
}
