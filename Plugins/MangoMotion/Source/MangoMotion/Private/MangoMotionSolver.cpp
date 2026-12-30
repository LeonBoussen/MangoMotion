// Copyright 2026 Leon Boussen. All Rights Reserved.
#include "MangoMotionSolver.h"
#include "ReferenceSkeleton.h"

using namespace MangoMotion;

namespace
{
	/** Orthonormal frame with X on Primary and Z on the plane normal of Primary/Secondary. */
	FQuat MakeFrame(const FVector& Primary, const FVector& Secondary)
	{
		const FVector X = Primary.GetSafeNormal(UE_SMALL_NUMBER, FVector::ForwardVector);
		FVector Z = X ^ Secondary.GetSafeNormal();
		if (Z.SizeSquared() < 1e-6) { Z = X ^ (FMath::Abs(X.Z) < 0.9 ? FVector::UpVector : FVector::ForwardVector); }
		Z.Normalize();
		return FQuat(FMatrix(X, Z ^ X, Z, FVector::ZeroVector)).GetNormalized();
	}

	FVector Reject(const FVector& V, const FVector& UnitAxis) { return V - UnitAxis * (V | UnitAxis); }

	/** Blend from a stable fallback direction to the measured one as the measurement gets reliable. */
	FVector BlendDir(const FVector& Fallback, const FVector& Measured, double Strength, double Lo, double Hi)
	{
		const FVector F = Fallback.GetSafeNormal();
		const FVector V = FMath::Lerp(F, Measured.GetSafeNormal(), FMath::SmoothStep(Lo, Hi, Strength));
		return V.GetSafeNormal(UE_SMALL_NUMBER, F);
	}

	double Median(TArray<double>& V) { V.Sort(); return V.IsEmpty() ? 0.0 : V[V.Num() / 2]; }
	double Percentile(TArray<double>& V, double P) { V.Sort(); return V.IsEmpty() ? 0.0 : V[FMath::Clamp((int32)(V.Num() * P), 0, V.Num() - 1)]; }
}

FMangoMotionCalibration FMangoMotionCalibration::Measure(TConstArrayView<FMangoMotionBodyFrame> Frames)
{
	TArray<double> Legs, Ankles;
	for (const FMangoMotionBodyFrame& F : Frames)
	{
		if (!F.bValid || F.Positions.Num() != NumJoints) { continue; }
		const TArray<FVector>& P = F.Positions;
		Legs.Add(FVector::Dist(P[LeftHip], P[LeftKnee]) + FVector::Dist(P[LeftKnee], P[LeftAnkle]));
		Legs.Add(FVector::Dist(P[RightHip], P[RightKnee]) + FVector::Dist(P[RightKnee], P[RightAnkle]));
		Ankles.Add(FMath::Min(P[LeftAnkle].Z, P[RightAnkle].Z));
	}
	FMangoMotionCalibration C;
	C.LegLength = Median(Legs);
	C.AnkleHeight = Percentile(Ankles, 0.2);
	return C;
}

int32 FMangoMotionSolver::FindBone(const TCHAR* Name) const { return Names.IndexOfByKey(FName(Name)); }

void FMangoMotionSolver::ToGlobal(const TArray<FTransform>& Local, TArray<FTransform>& Out) const
{
	Out.SetNum(Local.Num());
	for (int32 i = 0; i < Local.Num(); ++i) { Out[i] = Parents[i] == INDEX_NONE ? Local[i] : Local[i] * Out[Parents[i]]; }
}

bool FMangoMotionSolver::Init(const FReferenceSkeleton& Ref, FString& OutError)
{
	*this = FMangoMotionSolver();
	for (const FMeshBoneInfo& B : Ref.GetRawRefBoneInfo()) { Names.Add(B.Name); Parents.Add(B.ParentIndex); }
	RefLocal = Ref.GetRawRefBonePose();
	ToGlobal(RefLocal, RefGlobal);

	TArray<FString> Missing;
	auto Need = [&](const FString& N) { const int32 I = FindBone(*N); if (I == INDEX_NONE) { Missing.Add(N); } return I; };
	const int32 P = Need(TEXT("pelvis"));
	Head = Need(TEXT("head"));
	static const TCHAR* FingerNames[5] = { TEXT("thumb"), TEXT("index"), TEXT("middle"), TEXT("ring"), TEXT("pinky") };
	for (int32 S = 0; S < 2; ++S)
	{
		const FString Suffix = S == 0 ? TEXT("_l") : TEXT("_r");
		FSide& D = Sides[S];
		D.Clavicle = Need(TEXT("clavicle") + Suffix);
		D.UpperArm = Need(TEXT("upperarm") + Suffix);
		D.LowerArm = Need(TEXT("lowerarm") + Suffix);
		D.Hand = Need(TEXT("hand") + Suffix);
		D.Thigh = Need(TEXT("thigh") + Suffix);
		D.Calf = Need(TEXT("calf") + Suffix);
		D.Foot = Need(TEXT("foot") + Suffix);
		for (int32 T = 1; T <= 2; ++T)
		{
			const int32 Tw = FindBone(*FString::Printf(TEXT("lowerarm_twist_%02d%s"), T, *Suffix));
			if (Tw != INDEX_NONE) { D.ForearmTwist.Add(Tw); }
		}
		for (int32 F = 0; F < 5; ++F) for (int32 K = 0; K < 3; ++K)
		{
			D.Fingers[F][K] = FindBone(*FString::Printf(TEXT("%s_%02d%s"), FingerNames[F], K + 1, *Suffix));
		}
	}
	if (Missing.Num()) { OutError = TEXT("Skeleton lacks Epic-style bones: ") + FString::Join(Missing, TEXT(", ")); return false; }

	// Which way does this mesh face? Thighs give the right axis, up is Z.
	RightAxis = (RefPos(Sides[1].Thigh) - RefPos(Sides[0].Thigh)).GetSafeNormal2D();
	Facing = (RightAxis ^ FVector::UpVector).GetSafeNormal();
	TakeToComponent = FQuat(FVector::UpVector, FMath::Atan2(Facing.Y, Facing.X));

	const FVector MidThigh = (RefPos(Sides[0].Thigh) + RefPos(Sides[1].Thigh)) * 0.5;
	const FVector MidShoulder = (RefPos(Sides[0].UpperArm) + RefPos(Sides[1].UpperArm)) * 0.5;
	const FVector Up = MidShoulder - MidThigh;
	PelvisRef = MakeFrame(RefPos(Sides[1].Thigh) - RefPos(Sides[0].Thigh), Up);
	ChestRef = MakeFrame(RefPos(Sides[1].UpperArm) - RefPos(Sides[0].UpperArm), Up);
	// The tracker puts the nose about 4 degrees below the ears for people looking straight ahead.
	const double NoseDrop = FMath::DegreesToRadians(4.0);
	HeadRef = MakeFrame(RightAxis, Facing * FMath::Cos(NoseDrop) - FVector::UpVector * FMath::Sin(NoseDrop));

	for (int32 B = Parents[Sides[0].Clavicle]; B != INDEX_NONE && B != P; B = Parents[B]) { SpineChain.Insert(B, 0); }
	for (int32 B = Parents[Head]; B != INDEX_NONE && !SpineChain.Contains(B) && B != P; B = Parents[B]) { NeckChain.Insert(B, 0); }
	if (SpineChain.IsEmpty()) { OutError = TEXT("No spine between pelvis and clavicles"); return false; }

	for (FSide& D : Sides)
	{
		const FVector Sh = RefPos(D.UpperArm), El = RefPos(D.LowerArm), Wr = RefPos(D.Hand);
		const FVector ArmDir = (Wr - Sh).GetSafeNormal();
		const FVector Offset = Reject(El - Sh, ArmDir);
		const FVector Pole = Offset.Size() > 0.03 * FVector::Dist(Sh, Wr) ? Offset : Reject(-Facing, ArmDir);
		D.ArmRefNormal = (ArmDir ^ Pole).GetSafeNormal();
		D.ArmRefU = MakeFrame(El - Sh, D.ArmRefNormal);
		D.ArmRefL = MakeFrame(Wr - El, D.ArmRefNormal);

		const FVector Hip = RefPos(D.Thigh), Kn = RefPos(D.Calf), An = RefPos(D.Foot);
		const FVector LegNormal = ((An - Hip).GetSafeNormal() ^ Facing).GetSafeNormal();
		D.LegRefU = MakeFrame(Kn - Hip, LegNormal);
		D.LegRefL = MakeFrame(An - Kn, LegNormal);
		const int32 Ball = FindBone(&D == &Sides[0] ? TEXT("ball_l") : TEXT("ball_r"));
		const FVector ToeDir = Ball != INDEX_NONE ? (RefPos(Ball) - An).GetSafeNormal2D() : Facing;
		D.FootRef = MakeFrame(ToeDir, FVector::UpVector);

		const int32 Mid = D.Fingers[2][0], Idx = D.Fingers[1][0], Pky = D.Fingers[4][0];
		const bool bHasFingers = Mid != INDEX_NONE && Idx != INDEX_NONE && Pky != INDEX_NONE;
		const FVector Across = bHasFingers ? RefPos(Pky) - RefPos(Idx) : D.ArmRefNormal;
		D.HandRef = MakeFrame(bHasFingers ? RefPos(Mid) - Wr : Wr - El, Across);
		for (int32 F = 0; F < 5; ++F) for (int32 K = 0; K < 3; ++K)
		{
			const int32 B = D.Fingers[F][K];
			if (B == INDEX_NONE) { continue; }
			const int32 Next = K < 2 ? D.Fingers[F][K + 1] : INDEX_NONE;
			const int32 Prev = K > 0 ? D.Fingers[F][K - 1] : INDEX_NONE;
			const FVector Dir = Next != INDEX_NONE ? RefPos(Next) - RefPos(B) : Prev != INDEX_NONE ? RefPos(B) - RefPos(Prev) : RefPos(B) - Wr;
			D.FingerRef[F][K] = MakeFrame(Dir, Across);
		}
		LegLength += 0.5 * (FVector::Dist(Hip, Kn) + FVector::Dist(Kn, An));
	}

	TSet<int32> Set = { 0, P, Head };
	Set.Append(SpineChain); Set.Append(NeckChain);
	for (const FSide& D : Sides)
	{
		Set.Append({ D.UpperArm, D.LowerArm, D.Hand, D.Thigh, D.Calf, D.Foot });
		Set.Append(D.ForearmTwist);
		for (int32 F = 0; F < 5; ++F) for (int32 K = 0; K < 3; ++K) { if (D.Fingers[F][K] != INDEX_NONE) { Set.Add(D.Fingers[F][K]); } }
	}
	Driven = Set.Array();
	Driven.Sort();
	Pelvis = P;
	return true;
}

void FMangoMotionSolver::Solve(const FMangoMotionBodyFrame& Frame, const FMangoMotionCalibration& Cal, bool bRootMotion, TArray<FTransform>& OutLocal) const
{
	OutLocal = RefLocal;
	if (!IsValid() || Frame.Positions.Num() != NumJoints || !Cal.IsValid()) { return; }

	// Performer -> character: turn to the mesh's facing, scale by leg length, line the ankles up with the floor.
	const double Scale = LegLength / Cal.LegLength;
	const double RefAnkle = 0.5 * (RefPos(Sides[0].Foot).Z + RefPos(Sides[1].Foot).Z);
	const FVector Lift(0, 0, RefAnkle - Cal.AnkleHeight * Scale);
	TArray<FVector> J;
	J.Reserve(NumJoints);
	for (const FVector& V : Frame.Positions) { J.Add(TakeToComponent.RotateVector(V) * Scale + Lift); }
	const TArray<float>& C = Frame.Confidence;

	TArray<FQuat> Delta; Delta.Init(FQuat::Identity, Names.Num());
	TBitArray<> bSet(false, Names.Num());
	auto Drive = [&](int32 Bone, const FQuat& Q) { if (Bone != INDEX_NONE) { Delta[Bone] = Q; bSet[Bone] = true; } };

	// Torso
	const FVector MidHip = (J[LeftHip] + J[RightHip]) * 0.5, MidShoulder = (J[LeftShoulder] + J[RightShoulder]) * 0.5;
	const FVector Up = MidShoulder - MidHip;
	const FQuat PelvisD = MakeFrame(J[RightHip] - J[LeftHip], Up) * PelvisRef.Inverse();
	const FQuat ChestD = MakeFrame(J[RightShoulder] - J[LeftShoulder], Up) * ChestRef.Inverse();
	Drive(Pelvis, PelvisD);
	for (int32 i = 0; i < SpineChain.Num(); ++i) { Drive(SpineChain[i], FQuat::Slerp(PelvisD, ChestD, double(i + 1) / SpineChain.Num())); }

	const FVector MidEar = (J[LeftEar] + J[RightEar]) * 0.5;
	const FQuat HeadD = MakeFrame(J[RightEar] - J[LeftEar], J[Nose] - MidEar) * HeadRef.Inverse();
	for (int32 i = 0; i < NeckChain.Num(); ++i) { Drive(NeckChain[i], FQuat::Slerp(ChestD, HeadD, double(i + 1) / (NeckChain.Num() + 1))); }
	Drive(Head, HeadD);

	const FVector RefMidThigh = (RefPos(Sides[0].Thigh) + RefPos(Sides[1].Thigh)) * 0.5;
	const FVector PelvisPos = MidHip + PelvisD.RotateVector(RefPos(Pelvis) - RefMidThigh);

	for (int32 S = 0; S < 2; ++S)
	{
		const FSide& D = Sides[S];
		const int32 O = S;	// pose joints alternate left/right
		// Leg: two-bone IK to the measured ankle keeps planted feet planted despite different proportions.
		{
			const FVector H = PelvisPos + PelvisD.RotateVector(RefPos(D.Thigh) - RefPos(Pelvis));
			const FVector ObsH = J[LeftHip + O], ObsK = J[LeftKnee + O], ObsA = J[LeftAnkle + O];
			const double L1 = FVector::Dist(RefPos(D.Thigh), RefPos(D.Calf)), L2 = FVector::Dist(RefPos(D.Calf), RefPos(D.Foot));
			const FVector Dir = (ObsA - H).GetSafeNormal(UE_SMALL_NUMBER, -FVector::UpVector);
			const double Dist = FMath::Clamp(FVector::Dist(H, ObsA), FMath::Abs(L1 - L2) + 0.1, (L1 + L2) * 0.9995);
			const FVector ObsDir = (ObsA - ObsH).GetSafeNormal(UE_SMALL_NUMBER, Dir);
			const FVector ObsPole = Reject(ObsK - ObsH, ObsDir);
			const FVector RefLegDir = (RefPos(D.Foot) - RefPos(D.Thigh)).GetSafeNormal();
			const FVector Straight = FQuat::FindBetweenNormals(PelvisD.RotateVector(RefLegDir), Dir).RotateVector(PelvisD.RotateVector(Facing));
			const FVector PoleRaw = BlendDir(Reject(Straight, Dir), Reject(ObsPole, Dir), ObsPole.Size() / (L1 + L2), 0.03, 0.10);
			const FVector Pole = Reject(PoleRaw, Dir).GetSafeNormal(UE_SMALL_NUMBER, Straight);
			const double A = (L1 * L1 - L2 * L2 + Dist * Dist) / (2.0 * Dist);
			const FVector Knee = H + Dir * A + Pole * FMath::Sqrt(FMath::Max(0.0, L1 * L1 - A * A));
			const FVector Ankle = H + Dir * Dist;
			const FVector N = Dir ^ Pole;
			Drive(D.Thigh, MakeFrame(Knee - H, N) * D.LegRefU.Inverse());
			const FQuat CalfD = MakeFrame(Ankle - Knee, N) * D.LegRefL.Inverse();
			Drive(D.Calf, CalfD);
			const FVector Toe = J[LeftToe + O] - J[LeftHeel + O];
			// Shin gives "up" for the sole; the frame is only degenerate for a fully pointed foot.
			if (Toe.Size() > 1.0) { Drive(D.Foot, MakeFrame(Toe, Knee - Ankle) * D.FootRef.Inverse()); }
		}
		// Arm
		{
			const FVector Sh = J[LeftShoulder + O], El = J[LeftElbow + O], Wr = J[LeftWrist + O];
			const FVector ArmDir = (Wr - Sh).GetSafeNormal(UE_SMALL_NUMBER, (El - Sh).GetSafeNormal());
			const FVector ObsPole = Reject(El - Sh, ArmDir);
			const double Len = FVector::Dist(Sh, El) + FVector::Dist(El, Wr);
			const FVector RefDir = ChestD.RotateVector((RefPos(D.Hand) - RefPos(D.UpperArm)).GetSafeNormal());
			const FVector Straight = FQuat::FindBetweenNormals(RefDir, ArmDir).RotateVector(ChestD.RotateVector(D.ArmRefNormal));
			const FVector N = BlendDir(Straight, ArmDir ^ ObsPole, ObsPole.Size() / FMath::Max(Len, 1.0), 0.04, 0.14);
			Drive(D.UpperArm, MakeFrame(El - Sh, N) * D.ArmRefU.Inverse());
			const FQuat LowerD = MakeFrame(Wr - El, N) * D.ArmRefL.Inverse();
			Drive(D.LowerArm, LowerD);

			const int32 HB = S == 0 ? LeftHand : RightHand;
			const bool bHand = C[HB] > 0.2f && C[HB + 9] > 0.2f;
			FQuat HandD = LowerD;
			if (bHand) { HandD = MakeFrame(J[HB + 9] - J[HB], J[HB + 17] - J[HB + 5]) * D.HandRef.Inverse(); }
			else if (C[LeftIndex + O] > 0.5f && C[LeftPinky + O] > 0.5f)
			{
				// The pose model's knuckles are rough: only go half way towards them.
				const FQuat Rough = MakeFrame((J[LeftIndex + O] + J[LeftPinky + O]) * 0.5 - Wr, J[LeftPinky + O] - J[LeftIndex + O]) * D.HandRef.Inverse();
				HandD = FQuat::Slerp(LowerD, Rough, 0.5);
			}
			Drive(D.Hand, HandD);

			// Spread the wrist's roll along the forearm twist bones.
			FQuat Swing, Twist;
			(HandD * LowerD.Inverse()).ToSwingTwist((Wr - El).GetSafeNormal(), Swing, Twist);
			for (int32 T : D.ForearmTwist)
			{
				const FVector E0 = RefPos(D.LowerArm), W0 = RefPos(D.Hand);
				const double Along = FMath::Clamp(((RefPos(T) - E0) | (W0 - E0)) / FMath::Max((W0 - E0).SizeSquared(), 1.0), 0.0, 1.0);
				Drive(T, FQuat::Slerp(FQuat::Identity, Twist, Along) * LowerD);
			}
			if (bHand)
			{
				const FVector Across = J[HB + 17] - J[HB + 5];
				for (int32 F = 0; F < 5; ++F) for (int32 K = 0; K < 3; ++K)
				{
					const int32 A = HB + 1 + F * 4 + K;
					Drive(D.Fingers[F][K], MakeFrame(J[A + 1] - J[A], Across) * D.FingerRef[F][K].Inverse());
				}
			}
		}
	}

	// Component space -> local
	TArray<FTransform> Global; Global.SetNum(Names.Num());
	for (int32 i = 0; i < Names.Num(); ++i)
	{
		const FTransform Parent = Parents[i] == INDEX_NONE ? FTransform::Identity : Global[Parents[i]];
		FTransform G = RefLocal[i] * Parent;
		if (i == 0 && bRootMotion && Pelvis != 0) { G.AddToTranslation(FVector(MidHip.X, MidHip.Y, 0)); }
		if (i == Pelvis) { G.SetLocation(PelvisPos); }
		if (bSet[i]) { G.SetRotation((Delta[i] * RefGlobal[i].GetRotation()).GetNormalized()); }
		Global[i] = G;
		OutLocal[i] = G.GetRelativeTransform(Parent);
		OutLocal[i].NormalizeRotation();
	}
}
