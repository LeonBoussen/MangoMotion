#include "Misc/AutomationTest.h"
#include "VidMocapProcess.h"
#include "VidMocapSettings.h"
#include "VidMocapSolver.h"
#include "VidMocapStudio.h"
#include "VidMocapTracker.h"
#include "Misc/PackageName.h"
#include "Misc/Paths.h"
#include "Engine/SkeletalMesh.h"

#if WITH_DEV_AUTOMATION_TESTS
using namespace VidMocap;

namespace
{
	const TCHAR* Meshes[] = { TEXT("/Game/Characters/Mannequins/Meshes/SKM_Manny_Simple.SKM_Manny_Simple"), TEXT("/MetaHumanCharacter/Body/IdentityTemplate/SKM_Body.SKM_Body") };

	/** Observes a posed skeleton the way the tracker would: joints only, in take space (+X facing), scaled like another person. */
	FVidMocapBodyFrame Observe(const FVidMocapSolver& S, const TArray<FTransform>& G, double Scale)
	{
		FVidMocapBodyFrame F;
		F.bValid = true;
		F.Positions.Init(FVector::ZeroVector, NumJoints);
		F.Confidence.Init(1.f, NumJoints);
		auto Pos = [&](const FString& B) { return G[S.FindBone(*B)].GetLocation(); };
		auto Put = [&](int32 J, const FVector& C) { F.Positions[J] = FVector(C.Y, -C.X, C.Z) * Scale; };	// component -> take
		const FTransform HeadDelta = S.GetRefGlobal()[S.FindBone(TEXT("head"))].Inverse() * G[S.FindBone(TEXT("head"))];
		const FVector H0 = S.GetRefGlobal()[S.FindBone(TEXT("head"))].GetLocation();
		Put(LeftEar, HeadDelta.TransformPosition(H0 + FVector(7, 0, 8)));
		Put(RightEar, HeadDelta.TransformPosition(H0 + FVector(-7, 0, 8)));
		Put(Nose, HeadDelta.TransformPosition(H0 + FVector(0, 11, 8 - 11 * FMath::Tan(FMath::DegreesToRadians(4.0)))));
		static const TCHAR* Fingers[] = { TEXT("thumb"), TEXT("index"), TEXT("middle"), TEXT("ring"), TEXT("pinky") };
		for (int32 i = 0; i < 2; ++i)
		{
			const FString X = i == 0 ? TEXT("_l") : TEXT("_r");
			Put(LeftShoulder + i, Pos(TEXT("upperarm") + X)); Put(LeftElbow + i, Pos(TEXT("lowerarm") + X)); Put(LeftWrist + i, Pos(TEXT("hand") + X));
			Put(LeftHip + i, Pos(TEXT("thigh") + X)); Put(LeftKnee + i, Pos(TEXT("calf") + X)); Put(LeftAnkle + i, Pos(TEXT("foot") + X));
			const int32 Foot = S.FindBone(*(TEXT("foot") + X)), Ball = S.FindBone(*(TEXT("ball") + X));
			const FTransform FootDelta = S.GetRefGlobal()[Foot].Inverse() * G[Foot];
			const FVector A0 = S.GetRefGlobal()[Foot].GetLocation(), B0 = S.GetRefGlobal()[Ball].GetLocation();
			Put(LeftHeel + i, FootDelta.TransformPosition(FVector(A0.X, A0.Y, B0.Z)));
			Put(LeftToe + i, FootDelta.TransformPosition(B0));
			const int32 HB = i == 0 ? LeftHand : RightHand;
			Put(HB, Pos(TEXT("hand") + X));
			for (int32 f = 0; f < 5; ++f)
			{
				FVector K[3];
				for (int32 k = 0; k < 3; ++k) { K[k] = Pos(FString::Printf(TEXT("%s_%02d%s"), Fingers[f], k + 1, *X)); Put(HB + 1 + f * 4 + k, K[k]); }
				Put(HB + 4 + f * 4, K[2] + (K[2] - K[1]));
			}
		}
		return F;
	}
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FVidMocapSolverTest, "VidMocap.Solver.RoundTrip", EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FVidMocapSolverTest::RunTest(const FString&)
{
	for (const TCHAR* Path : Meshes)
	{
		if (FCString::Strncmp(Path, TEXT("/Game/"), 6) == 0 && !FPackageName::DoesPackageExist(FPackageName::ObjectPathToPackageName(FString(Path))))
		{
			AddInfo(FString::Printf(TEXT("Skipped, not in this project: %s"), Path));		// Epic's mannequin is not in the repository
			continue;
		}
		USkeletalMesh* Mesh = LoadObject<USkeletalMesh>(nullptr, Path);
		if (!TestNotNull(Path, Mesh)) { continue; }
		FVidMocapSolver S; FString Error;
		if (!TestTrue(TEXT("Init ") + Error, S.Init(Mesh->GetRefSkeleton(), Error))) { continue; }
		const FVidMocapCalibration Cal = FVidMocapCalibration::Measure(MakeArrayView({ Observe(S, S.GetRefGlobal(), 0.9) }));

		struct FCase { const TCHAR* Name; TArray<TPair<const TCHAR*, FRotator>> Turns; FVector Move; double ElbowL = 0, ElbowR = 0; };
		// Rotations are applied in component space around the joint.
		const TArray<FCase> Cases = {
			{ TEXT("reference"), {}, FVector::ZeroVector },
			{ TEXT("moved"), {}, FVector(40, -25, -8) },
			{ TEXT("arm forward, elbow bent"), { { TEXT("upperarm_l"), FRotator(0, 60, 20) } }, FVector::ZeroVector, 70, 0 },
			{ TEXT("right arm up"), { { TEXT("upperarm_r"), FRotator(-80, 0, 0) } }, FVector::ZeroVector, 0, 100 },
			{ TEXT("knee lift"), { { TEXT("thigh_r"), FRotator(0, 0, -70) }, { TEXT("calf_r"), FRotator(0, 0, 80) } }, FVector::ZeroVector },
			{ TEXT("turned around"), { { TEXT("pelvis"), FRotator(0, 170, 0) } }, FVector::ZeroVector },
			{ TEXT("head turn"), { { TEXT("head"), FRotator(0, 35, 0) } }, FVector::ZeroVector },
		};
		for (const FCase& Case : Cases)
		{
			TArray<FTransform> Local = S.GetRefLocal(), Want, Got, Out;
			for (const auto& T : Case.Turns)
			{
				S.ToGlobal(Local, Want);
				const int32 B = S.FindBone(T.Key);
				const FQuat Parent = Want[S.GetParents()[B]].GetRotation();
				Local[B].SetRotation(Parent.Inverse() * T.Value.Quaternion() * Want[B].GetRotation());
			}
			// Elbows only flex about their own hinge; roll outside it cannot be seen in joint positions.
			auto Flex = [&](const TCHAR* Up, const TCHAR* Lo, const TCHAR* Ha, double Deg)
			{
				if (Deg == 0) { return; }
				S.ToGlobal(Local, Want);
				const int32 B = S.FindBone(Lo);
				const FVector E = Want[B].GetLocation();
				const FVector Hinge = ((E - Want[S.FindBone(Up)].GetLocation()) ^ (Want[S.FindBone(Ha)].GetLocation() - E)).GetSafeNormal();
				const FQuat Parent = Want[S.GetParents()[B]].GetRotation();
				Local[B].SetRotation(Parent.Inverse() * FQuat(Hinge, FMath::DegreesToRadians(Deg)) * Want[B].GetRotation());
			};
			Flex(TEXT("upperarm_l"), TEXT("lowerarm_l"), TEXT("hand_l"), Case.ElbowL);
			Flex(TEXT("upperarm_r"), TEXT("lowerarm_r"), TEXT("hand_r"), Case.ElbowR);
			Local[S.FindBone(TEXT("pelvis"))].AddToTranslation(S.GetRefGlobal()[0].GetRotation().UnrotateVector(Case.Move));
			S.ToGlobal(Local, Want);
			const FVidMocapBodyFrame Frame = Observe(S, Want, 0.9);
			double WorstPos = 0, WorstRot = 0; FName PosBone, RotBone;
			for (bool bRoot : { false, true })
			{
				S.Solve(Frame, Cal, bRoot, Out);
				S.ToGlobal(Out, Got);
				for (const TCHAR* N : { TEXT("pelvis"), TEXT("head"), TEXT("upperarm_l"), TEXT("lowerarm_l"), TEXT("hand_l"), TEXT("upperarm_r"), TEXT("lowerarm_r"), TEXT("hand_r"),
					TEXT("index_03_l"), TEXT("pinky_02_r"), TEXT("thumb_02_l"), TEXT("thigh_l"), TEXT("calf_l"), TEXT("foot_l"), TEXT("thigh_r"), TEXT("calf_r"), TEXT("foot_r") })
				{
					const int32 B = S.FindBone(N);
					const double DP = FVector::Dist(Want[B].GetLocation(), Got[B].GetLocation());
					const double DR = FMath::RadiansToDegrees(Want[B].GetRotation().AngularDistance(Got[B].GetRotation()));
					if (DP > WorstPos) { WorstPos = DP; PosBone = B == INDEX_NONE ? NAME_None : FName(N); }
					if (DR > WorstRot) { WorstRot = DR; RotBone = FName(N); }
				}
			}
			AddInfo(FString::Printf(TEXT("%s / %s: worst position %.2f cm (%s), worst rotation %.2f deg (%s)"), *Mesh->GetName(), Case.Name, WorstPos, *PosBone.ToString(), WorstRot, *RotBone.ToString()));
			TestTrue(FString::Printf(TEXT("%s / %s position %.2f cm at %s"), *Mesh->GetName(), Case.Name, WorstPos, *PosBone.ToString()), WorstPos < 2.0);
			TestTrue(FString::Printf(TEXT("%s / %s rotation %.2f deg at %s"), *Mesh->GetName(), Case.Name, WorstRot, *RotBone.ToString()), WorstRot < 6.0);
		}
	}
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FVidMocapStudioParseTest, "VidMocap.Studio.Parse", EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FVidMocapStudioParseTest::RunTest(const FString&)
{
	FString Control, Token, Url, Join;
	using UStudio = UVidMocapStudioSubsystem;
	TestTrue(TEXT("ready"), UStudio::ParseReady(TEXT(R"({"event":"studio","control":"http://127.0.0.1:5123/","token":"abc","operator_url":"http://127.0.0.1:5123/?token=abc","join_url":"https://192.168.1.10:8443/j/X","qr_png":"C:/q.png"})"), Control, Token, Url, Join));
	TestEqual(TEXT("control"), Control, FString(TEXT("http://127.0.0.1:5123")));
	TestEqual(TEXT("join"), Join, FString(TEXT("https://192.168.1.10:8443/j/X")));
	TestFalse(TEXT("control on another machine"), UStudio::ParseReady(TEXT(R"({"event":"studio","control":"http://192.168.1.10:5123","token":"abc"})"), Control, Token, Url, Join));
	TestFalse(TEXT("control that only looks local"), UStudio::ParseReady(TEXT(R"({"event":"studio","control":"http://127.0.0.1:80@evil.example","token":"abc"})"), Control, Token, Url, Join));
	TestFalse(TEXT("no token"), UStudio::ParseReady(TEXT(R"({"event":"studio","control":"http://127.0.0.1:5123"})"), Control, Token, Url, Join));
	TestFalse(TEXT("other event"), UStudio::ParseReady(TEXT(R"({"event":"status","message":"x"})"), Control, Token, Url, Join));

	FVidMocapStudioState S;
	TestTrue(TEXT("state"), FVidMocapStudioState::Parse(TEXT(R"({"recording":true,"session":"A","join_url":"https://h/j/1","elapsed":3.5,"cameras":[
		{"id":"cam1","label":"Left","type":"phone","role":"face","connected":true,"ready":true,"recording":true,"battery":0.1,"width":1920,"height":1080,"fps":29.97,"sync_ms":4.0,"upload":0.25,"error":null,"warnings":["Left battery is low"],"thumb":"/api/thumb/cam1"},
		{"id":"cam2","label":null,"type":"usb","role":"body","connected":false,"ready":false,"battery":null,"sync_ms":null,"upload":0.75},
		{"label":"no id"}, null, 7, {"id":"cam1"}],
		"last_session":{"name":"A","path":"D:/t/A","complete":false,"warnings":["w1"]}})"), S));
	TestTrue(TEXT("recording"), S.bRecording);
	if (TestEqual(TEXT("cameras, without junk and doubles"), S.Cameras.Num(), 2))
	{
		TestEqual(TEXT("role"), S.Cameras[0].Role, FString(TEXT("face")));
		TestEqual(TEXT("width"), S.Cameras[0].Width, 1920);
		TestTrue(TEXT("null error is no error, but low battery warns"), S.Cameras[0].Error.IsEmpty() && S.Cameras[0].Warning().Contains(TEXT("battery")));
		TestEqual(TEXT("unknown battery"), S.Cameras[1].Battery, -1.f);
		TestEqual(TEXT("unknown sync"), S.Cameras[1].SyncMs, -1.f);
		TestEqual(TEXT("label falls back to the id"), S.Cameras[1].Label, FString(TEXT("cam2")));
		TestTrue(TEXT("lost connection warns"), S.Cameras[1].Warning().Contains(TEXT("Connection lost")));
	}
	TestEqual(TEXT("slowest upload"), S.UploadProgress(), 0.25f);
	TestTrue(TEXT("last session"), S.LastPath == TEXT("D:/t/A") && !S.bLastComplete && S.LastWarnings.Num() == 1);
	TestTrue(TEXT("nulls everywhere"), FVidMocapStudioState::Parse(TEXT(R"({"recording":false,"session":null,"elapsed":null,"cameras":[],"last_session":null})"), S));
	TestTrue(TEXT("no cameras"), S.LastPath.IsEmpty() && S.WhyNotRecord().Contains(TEXT("at least one camera")));
	TestFalse(TEXT("html page"), FVidMocapStudioState::Parse(TEXT("<html>502</html>"), S));
	TestFalse(TEXT("empty"), FVidMocapStudioState::Parse(TEXT(""), S));

	TestTrue(TEXT("phase and warnings"), FVidMocapStudioState::Parse(TEXT(R"({"phase":"countdown","countdown":2.5,"notices":["n"],"recording":false,"cameras":[{"id":"a","connected":true,"ready":true,"warnings":["Turn the phone"]}]})"), S)
		&& S.Phase == TEXT("countdown") && S.Countdown == 2.5f && S.Notices.Num() == 1 && S.Cameras[0].Warning() == TEXT("Turn the phone"));
	TestTrue(TEXT("finishing without a phase field"), FVidMocapStudioState::Parse(TEXT(R"({"recording":false,"cameras":[],"last_session":{"path":"a","complete":false}})"), S) && S.Phase == TEXT("finishing"));

	FVidMocapStudioState R;
	FVidMocapCamera A; A.Id = TEXT("a"); A.Label = TEXT("Left"); A.bConnected = A.bReady = true;
	R.Cameras = { A };
	TestTrue(TEXT("one ready camera can record"), R.WhyNotRecord().IsEmpty());
	A.Id = TEXT("b"); A.Label = TEXT("Right"); A.bReady = false; R.Cameras.Add(A);
	TestTrue(TEXT("names the camera that is not ready"), R.WhyNotRecord().Contains(TEXT("Right")));
	R.Cameras[1].bConnected = false;
	TestTrue(TEXT("a phone that left does not block"), R.WhyNotRecord().IsEmpty());

	FString Error;
	TestTrue(TEXT("ok"), UStudio::ParseReply(TEXT(R"({"ok":true})"), Error) && Error.IsEmpty());
	TestTrue(TEXT("refused"), !UStudio::ParseReply(TEXT(R"({"ok":false,"error":"No cameras"})"), Error) && Error == TEXT("No cameras"));
	TestTrue(TEXT("nonsense still has a message"), !UStudio::ParseReply(TEXT("oops"), Error) && !Error.IsEmpty());
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FVidMocapSessionTest, "VidMocap.Tracker.Session", EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FVidMocapSessionTest::RunTest(const FString&)
{
	FVidMocapQuality Q;
	TestTrue(TEXT("quality"), FVidMocapQuality::Parse(TEXT(R"({"event":"quality","cameras":[{"id":"cam1","used":true,"reproj_px":3.1,"coverage":0.93,"note":""},{"id":"cam2","used":false,"reproj_px":null,"note":"moved"}],"score":82.4,"advice":["Move camera 2"]})"), Q));
	TestTrue(TEXT("score"), FMath::IsNearlyEqual(Q.Score, 82.4f, 0.01f) && Q.Word() == TEXT("Good"));
	TestTrue(TEXT("cameras"), Q.Cameras.Num() == 2 && Q.Cameras[0].bUsed && !Q.Cameras[1].bUsed && Q.Cameras[1].ReprojPx == -1.f && Q.Cameras[1].Note == TEXT("moved"));
	TestEqual(TEXT("advice"), Q.Advice.Num(), 1);
	TestTrue(TEXT("no score"), FVidMocapQuality::Parse(TEXT(R"({"event":"quality","score":null})"), Q) && Q.Score == -1.f && Q.Word() == TEXT("Unknown"));
	TestFalse(TEXT("other event"), FVidMocapQuality::Parse(TEXT(R"({"event":"done"})"), Q));

	using UTracker = UVidMocapTrackerSubsystem;
	FString Error;
	auto Mode = [&Error](const TCHAR* Cameras) { Error.Reset(); return UTracker::SessionModeFromJson(FString::Printf(TEXT(R"({"version":1,"kind":"session","cameras":[%s]})"), Cameras), Error); };
	TestEqual(TEXT("body only"), Mode(TEXT(R"({"id":"a","role":"body"},{"id":"b"})")), FString(TEXT("body")));
	TestEqual(TEXT("with a close-up"), Mode(TEXT(R"({"id":"a","role":"body"},{"id":"b","role":"face"})")), FString(TEXT("both")));
	TestEqual(TEXT("face only"), Mode(TEXT(R"({"id":"b","role":"face"})")), FString(TEXT("face")));
	TestTrue(TEXT("empty session is an error"), Mode(TEXT("")).IsEmpty() && !Error.IsEmpty());
	Error.Reset();
	TestTrue(TEXT("a take is not a session"), UTracker::SessionModeFromJson(TEXT(R"({"version":1,"kind":"body"})"), Error).IsEmpty() && !Error.IsEmpty());

	TestTrue(TEXT("relative tracker folder"), UVidMocapSettings::ResolvePath(TEXT("../tracker")).Equals(FPaths::ConvertRelativePathToFull(FPaths::ProjectDir() / TEXT("../tracker")), ESearchCase::IgnoreCase));
	TestFalse(TEXT("no dots left"), UVidMocapSettings::ResolvePath(TEXT("../tracker")).Contains(TEXT("..")));
	TestEqual(TEXT("absolute tracker folder"), UVidMocapSettings::ResolvePath(TEXT("E:/tools/tracker")), FString(TEXT("E:/tools/tracker")));

	TestTrue(TEXT("normal argument"), FVidMocapProcess::IsSafeArg(TEXT("D:/My videos/a.mp4")));
	for (const TCHAR* Bad : { TEXT(""), TEXT("a\" --x"), TEXT("--take"), TEXT("dir\\"), TEXT("a\nb") }) { TestFalse(Bad, FVidMocapProcess::IsSafeArg(Bad)); }
	return true;
}
#endif
