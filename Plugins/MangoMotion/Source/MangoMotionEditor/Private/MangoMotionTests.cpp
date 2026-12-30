// Copyright 2026 Leon Boussen. All Rights Reserved.
#include "Misc/AutomationTest.h"
#include "MangoMotionHome.h"
#include "MangoMotionProcess.h"
#include "MangoMotionSettings.h"
#include "MangoMotionSetup.h"
#include "MangoMotionSolver.h"
#include "MangoMotionStudio.h"
#include "MangoMotionTracker.h"
#include "HAL/FileManager.h"
#include "Misc/FileHelper.h"
#include "Misc/PackageName.h"
#include "Misc/Paths.h"
#include "Engine/SkeletalMesh.h"

#if WITH_DEV_AUTOMATION_TESTS
using namespace MangoMotion;

namespace
{
	const TCHAR* Meshes[] = { TEXT("/Game/Characters/Mannequins/Meshes/SKM_Manny_Simple.SKM_Manny_Simple"), TEXT("/MetaHumanCharacter/Body/IdentityTemplate/SKM_Body.SKM_Body") };

	/** Observes a posed skeleton the way the tracker would: joints only, in take space (+X facing), scaled like another person. */
	FMangoMotionBodyFrame Observe(const FMangoMotionSolver& S, const TArray<FTransform>& G, double Scale)
	{
		FMangoMotionBodyFrame F;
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

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FMangoMotionSolverTest, "MangoMotion.Solver.RoundTrip", EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FMangoMotionSolverTest::RunTest(const FString&)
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
		FMangoMotionSolver S; FString Error;
		if (!TestTrue(TEXT("Init ") + Error, S.Init(Mesh->GetRefSkeleton(), Error))) { continue; }
		const FMangoMotionCalibration Cal = FMangoMotionCalibration::Measure(MakeArrayView({ Observe(S, S.GetRefGlobal(), 0.9) }));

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
			const FMangoMotionBodyFrame Frame = Observe(S, Want, 0.9);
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

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FMangoMotionStudioParseTest, "MangoMotion.Studio.Parse", EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FMangoMotionStudioParseTest::RunTest(const FString&)
{
	FString Control, Token, Url, Join;
	using UStudio = UMangoMotionStudioSubsystem;
	TestTrue(TEXT("ready"), UStudio::ParseReady(TEXT(R"({"event":"studio","control":"http://127.0.0.1:5123/","token":"abc","operator_url":"http://127.0.0.1:5123/?token=abc","join_url":"https://192.168.1.10:8443/j/X","qr_png":"C:/q.png"})"), Control, Token, Url, Join));
	TestEqual(TEXT("control"), Control, FString(TEXT("http://127.0.0.1:5123")));
	TestEqual(TEXT("join"), Join, FString(TEXT("https://192.168.1.10:8443/j/X")));
	TestFalse(TEXT("control on another machine"), UStudio::ParseReady(TEXT(R"({"event":"studio","control":"http://192.168.1.10:5123","token":"abc"})"), Control, Token, Url, Join));
	TestFalse(TEXT("control that only looks local"), UStudio::ParseReady(TEXT(R"({"event":"studio","control":"http://127.0.0.1:80@evil.example","token":"abc"})"), Control, Token, Url, Join));
	TestFalse(TEXT("no token"), UStudio::ParseReady(TEXT(R"({"event":"studio","control":"http://127.0.0.1:5123"})"), Control, Token, Url, Join));
	TestFalse(TEXT("other event"), UStudio::ParseReady(TEXT(R"({"event":"status","message":"x"})"), Control, Token, Url, Join));

	FMangoMotionStudioState S;
	TestTrue(TEXT("state"), FMangoMotionStudioState::Parse(TEXT(R"({"recording":true,"session":"A","join_url":"https://h/j/1","elapsed":3.5,"cameras":[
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
	TestTrue(TEXT("nulls everywhere"), FMangoMotionStudioState::Parse(TEXT(R"({"recording":false,"session":null,"elapsed":null,"cameras":[],"last_session":null})"), S));
	TestTrue(TEXT("no cameras"), S.LastPath.IsEmpty() && S.WhyNotRecord().Contains(TEXT("at least one camera")));
	TestFalse(TEXT("html page"), FMangoMotionStudioState::Parse(TEXT("<html>502</html>"), S));
	TestFalse(TEXT("empty"), FMangoMotionStudioState::Parse(TEXT(""), S));

	TestTrue(TEXT("phase and warnings"), FMangoMotionStudioState::Parse(TEXT(R"({"phase":"countdown","countdown":2.5,"notices":["n"],"recording":false,"cameras":[{"id":"a","connected":true,"ready":true,"warnings":["Turn the phone"]}]})"), S)
		&& S.Phase == TEXT("countdown") && S.Countdown == 2.5f && S.Notices.Num() == 1 && S.Cameras[0].Warning() == TEXT("Turn the phone"));
	TestTrue(TEXT("finishing without a phase field"), FMangoMotionStudioState::Parse(TEXT(R"({"recording":false,"cameras":[],"last_session":{"path":"a","complete":false}})"), S) && S.Phase == TEXT("finishing"));

	FMangoMotionStudioState R;
	FMangoMotionCamera A; A.Id = TEXT("a"); A.Label = TEXT("Left"); A.bConnected = A.bReady = true;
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

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FMangoMotionSessionTest, "MangoMotion.Tracker.Session", EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FMangoMotionSessionTest::RunTest(const FString&)
{
	FMangoMotionQuality Q;
	TestTrue(TEXT("quality"), FMangoMotionQuality::Parse(TEXT(R"({"event":"quality","cameras":[{"id":"cam1","used":true,"reproj_px":3.1,"coverage":0.93,"note":""},{"id":"cam2","used":false,"reproj_px":null,"note":"moved"}],"score":82.4,"advice":["Move camera 2"]})"), Q));
	TestTrue(TEXT("score"), FMath::IsNearlyEqual(Q.Score, 82.4f, 0.01f) && Q.Word() == TEXT("Good"));
	TestTrue(TEXT("cameras"), Q.Cameras.Num() == 2 && Q.Cameras[0].bUsed && !Q.Cameras[1].bUsed && Q.Cameras[1].ReprojPx == -1.f && Q.Cameras[1].Note == TEXT("moved"));
	TestEqual(TEXT("advice"), Q.Advice.Num(), 1);
	TestTrue(TEXT("no score"), FMangoMotionQuality::Parse(TEXT(R"({"event":"quality","score":null})"), Q) && Q.Score == -1.f && Q.Word() == TEXT("Unknown"));
	TestFalse(TEXT("other event"), FMangoMotionQuality::Parse(TEXT(R"({"event":"done"})"), Q));

	using UTracker = UMangoMotionTrackerSubsystem;
	FString Error;
	auto Mode = [&Error](const TCHAR* Cameras) { Error.Reset(); return UTracker::SessionModeFromJson(FString::Printf(TEXT(R"({"version":1,"kind":"session","cameras":[%s]})"), Cameras), Error); };
	TestEqual(TEXT("body only"), Mode(TEXT(R"({"id":"a","role":"body"},{"id":"b"})")), FString(TEXT("body")));
	TestEqual(TEXT("with a close-up"), Mode(TEXT(R"({"id":"a","role":"body"},{"id":"b","role":"face"})")), FString(TEXT("both")));
	TestEqual(TEXT("face only"), Mode(TEXT(R"({"id":"b","role":"face"})")), FString(TEXT("face")));
	TestTrue(TEXT("empty session is an error"), Mode(TEXT("")).IsEmpty() && !Error.IsEmpty());
	Error.Reset();
	TestTrue(TEXT("a take is not a session"), UTracker::SessionModeFromJson(TEXT(R"({"version":1,"kind":"body"})"), Error).IsEmpty() && !Error.IsEmpty());

	TestTrue(TEXT("relative folder"), UMangoMotionSettings::ResolvePath(TEXT("../Takes")).Equals(FPaths::ConvertRelativePathToFull(FPaths::ProjectDir() / TEXT("../Takes")), ESearchCase::IgnoreCase));
	TestFalse(TEXT("no dots left"), UMangoMotionSettings::ResolvePath(TEXT("../Takes")).Contains(TEXT("..")));
	TestEqual(TEXT("absolute folder"), UMangoMotionSettings::ResolvePath(TEXT("E:/my/takes")), FString(TEXT("E:/my/takes")));

	TestTrue(TEXT("normal argument"), FMangoMotionProcess::IsSafeArg(TEXT("D:/My videos/a.mp4")));
	for (const TCHAR* Bad : { TEXT(""), TEXT("a\" --x"), TEXT("--take"), TEXT("dir\\"), TEXT("a\nb") }) { TestFalse(Bad, FMangoMotionProcess::IsSafeArg(Bad)); }
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FMangoMotionHomeTest, "MangoMotion.Setup.Home", EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FMangoMotionHomeTest::RunTest(const FString&)
{
	using FHome = FMangoMotionHome;
	const FString File = TEXT(R"({"schema":1,"home":"D:/MangoMotion"})");
	FHome H = FHome::Find(TEXT("E:\\From env\\"), TEXT("F:/setting"), File);
	TestTrue(TEXT("the environment wins"), H.Dir == TEXT("E:/From env") && H.IsFixed() && H.Python() == TEXT("E:/From env/venv/Scripts/python.exe"));
	H = FHome::Find(TEXT(" "), TEXT("F:/setting"), File);
	TestTrue(TEXT("then the project setting"), H.Dir == TEXT("F:/setting") && H.IsFixed());
	H = FHome::Find(TEXT(""), TEXT(""), File);
	TestTrue(TEXT("then install.json"), H.Dir == TEXT("D:/MangoMotion") && H.From == FHome::EFrom::InstallFile && !H.IsFixed());
	for (const TCHAR* Bad : { TEXT(""), TEXT("oops"), TEXT("{}"), TEXT(R"({"home":null})"), TEXT(R"({"home":""})") }) { TestTrue(Bad, FHome::Find(TEXT(""), TEXT(""), Bad).From == FHome::EFrom::Nowhere); }

	bool bGpu = false;
	TestTrue(TEXT("same lock"), FHome::Fits(TEXT(R"({"schema":1,"lock":"ABcd","gpu":false})"), TEXT("abcd"), TEXT("ef"), bGpu) && !bGpu);
	TestTrue(TEXT("same lock, with the NVIDIA model"), FHome::Fits(TEXT(R"({"schema":1,"lock":"ef","gpu":true})"), TEXT("abcd"), TEXT("ef"), bGpu) && bGpu);
	TestTrue(TEXT("an older lock, and it is still known that the NVIDIA model is there"), !FHome::Fits(TEXT(R"({"schema":1,"lock":"abcd","gpu":true})"), TEXT("abcd"), TEXT("ef"), bGpu) && bGpu);
	TestFalse(TEXT("no lock"), FHome::Fits(TEXT(R"({"schema":1,"lock":""})"), TEXT(""), TEXT(""), bGpu));
	TestFalse(TEXT("damaged file"), FHome::Fits(TEXT("oops"), TEXT("abcd"), TEXT("ef"), bGpu));

	const FString Dir = FPaths::ConvertRelativePathToFull(FPaths::ProjectIntermediateDir() / TEXT("MangoMotionTest"));
	IFileManager::Get().DeleteDirectory(*Dir, false, true);
	FFileHelper::SaveStringToFile(TEXT("abc"), *(Dir / TEXT("a.txt")), FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
	TestEqual(TEXT("SHA-256"), FHome::Sha256(Dir / TEXT("a.txt")), FString(TEXT("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")));
	TestTrue(TEXT("SHA-256 of nothing"), FHome::Sha256(Dir / TEXT("none.txt")).IsEmpty());
	for (const TCHAR* Name : { TEXT("requirements.lock"), TEXT("requirements_gpu.lock"), TEXT("setup.ps1"), TEXT("mangomotion/__main__.py") }) { TestTrue(FString(Name) + TEXT(" is in the plugin"), FPaths::FileExists(FHome::TrackerDir() / Name)); }
	H.Dir = Dir;
	TestTrue(TEXT("nothing installed there"), H.Check(bGpu) == EMangoMotionSetupState::Missing);
	FFileHelper::SaveStringToFile(TEXT("x"), *H.Python());
	TestTrue(TEXT("python without ready.json"), H.Check(bGpu) == EMangoMotionSetupState::Outdated);
	FFileHelper::SaveStringToFile(FString::Printf(TEXT(R"({"schema":1,"lock":"%s","gpu":false})"), *FHome::Sha256(FHome::TrackerDir() / TEXT("requirements.lock"))), *(Dir / TEXT("ready.json")));
	TestTrue(TEXT("ready"), H.Check(bGpu) == EMangoMotionSetupState::Ready);

	TestTrue(TEXT("normal folders"), FHome::WhyNotPath(TEXT("D:/MangoMotion")).IsEmpty() && FHome::WhyNotPath(TEXT("C:\\My tools\\Mango (1)")).IsEmpty());
	for (const FString& Bad : { FString(TEXT("")), FString(TEXT("D:/")), FString(TEXT("MangoMotion")), FString(TEXT("//server/share/x")), FString(TEXT("D:/J\u00F6rg")), FString(TEXT("D:/a&b")), FString(TEXT("D:/a/../b")), TEXT("D:/") + FString::ChrN(120, 'a') }) { TestFalse(TEXT("refused: ") + Bad, FHome::WhyNotPath(Bad).IsEmpty()); }
	TestFalse(TEXT("not inside the plugin"), FHome::WhyNot(FHome::TrackerDir() / TEXT("x"), false).IsEmpty());
	TestEqual(TEXT("a drive gets a folder"), FHome::Tidy(TEXT("D:\\")), FString(TEXT("D:/MangoMotion")));
	TestEqual(TEXT("an installation stays"), FHome::Tidy(Dir), Dir);
	IFileManager::Get().Delete(*(Dir / TEXT("ready.json")));
	TestEqual(TEXT("a folder with other files gets a subfolder"), FHome::Tidy(Dir), Dir / TEXT("MangoMotion"));
	TestTrue(TEXT("suggestion can be used"), FHome::WhyNotPath(FHome::Suggest()).IsEmpty());
	IFileManager::Get().DeleteDirectory(*Dir, false, true);
	return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FMangoMotionSetupEventTest, "MangoMotion.Setup.Events", EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FMangoMotionSetupEventTest::RunTest(const FString&)
{
	using FEvent = FMangoMotionSetupEvent;
	FEvent E;
	TestTrue(TEXT("step"), FEvent::Parse(TEXT(R"({"event":"step","index":2,"count":5,"message":"Packages"})"), E) && E.Kind == FEvent::EKind::Step && E.Index == 2 && E.Count == 5 && E.Message == TEXT("Packages"));
	TestTrue(TEXT("progress"), FEvent::Parse(TEXT(R"({"event":"progress","value":0.42})"), E) && E.Kind == FEvent::EKind::Progress && FMath::IsNearlyEqual(E.Value, 0.42f));
	TestTrue(TEXT("progress stays in range"), FEvent::Parse(TEXT(R"({"event":"progress","value":7})"), E) && E.Value == 1.f);
	TestTrue(TEXT("done"), FEvent::Parse(TEXT(R"({"event":"done","home":"D:/MangoMotion"})"), E) && E.Kind == FEvent::EKind::Done && E.Home == TEXT("D:/MangoMotion"));
	TestTrue(TEXT("error"), FEvent::Parse(TEXT(R"({"event":"error","message":"No internet","fix":"Connect"})"), E) && E.Kind == FEvent::EKind::Error && E.Message == TEXT("No internet") && E.Fix == TEXT("Connect"));
	TestTrue(TEXT("an error always says something"), FEvent::Parse(TEXT(R"({"event":"error"})"), E) && !E.Message.IsEmpty());
	for (const TCHAR* Bad : { TEXT(""), TEXT("Downloading"), TEXT("{}"), TEXT(R"({"event":"other"})"), TEXT(R"({"event":"progress","value":"x"})"), TEXT(R"({"event":"step"})") }) { TestFalse(Bad, FEvent::Parse(Bad, E)); }
	return true;
}
#endif
