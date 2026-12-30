// Copyright 2026 Leon Boussen. All Rights Reserved.
#include "MangoMotionLiveLinkSource.h"
#include "MangoMotionSettings.h"
#include "Common/UdpSocketBuilder.h"
#include "Dom/JsonObject.h"
#include "Engine/SkeletalMesh.h"
#include "HAL/PlatformTime.h"
#include "ILiveLinkClient.h"
#include "Interfaces/IPv4/IPv4Endpoint.h"
#include "Roles/LiveLinkAnimationRole.h"
#include "Roles/LiveLinkAnimationTypes.h"
#include "Roles/LiveLinkBasicRole.h"
#include "Roles/LiveLinkBasicTypes.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "SocketSubsystem.h"

#define LOCTEXT_NAMESPACE "MangoMotion"

const FName FMangoMotionLiveLinkSource::BodySubject(TEXT("MangoMotionBody"));
const FName FMangoMotionLiveLinkSource::FaceSubject(TEXT("MangoMotionFace"));

FMangoMotionLiveLinkSource::FMangoMotionLiveLinkSource(int32 InPort) : Port(InPort) {}
FMangoMotionLiveLinkSource::~FMangoMotionLiveLinkSource() { Close(); }

void FMangoMotionLiveLinkSource::ReceiveClient(ILiveLinkClient* InClient, FGuid InSourceGuid)
{
	Client = InClient;
	SourceGuid = InSourceGuid;

	InitSolver();

	// Loopback only: nothing from the network can reach this.
	Socket = FUdpSocketBuilder(TEXT("MangoMotionLive")).AsNonBlocking().BoundToEndpoint(FIPv4Endpoint(FIPv4Address(127, 0, 0, 1), (uint16)Port)).WithReceiveBufferSize(1 << 20).Build();
	if (!Socket) { Error = FString::Printf(TEXT("Port %d is in use"), Port); return; }
	Receiver = MakeUnique<FUdpSocketReceiver>(Socket, FTimespan::FromMilliseconds(5), TEXT("MangoMotionLiveRecv"));
	Receiver->OnDataReceived().BindRaw(this, &FMangoMotionLiveLinkSource::OnData);
	Receiver->Start();
}

void FMangoMotionLiveLinkSource::InitSolver()
{
	const TSoftObjectPtr<USkeletalMesh>& Setting = GetDefault<UMangoMotionSettings>()->LiveBodyMesh;
	SolverMesh = Setting.ToSoftObjectPath();
	Solver = FMangoMotionSolver();
	CalibrationFrames.Reset();
	Error.Reset();
	if (USkeletalMesh* Mesh = Setting.LoadSynchronous()) { Solver.Init(Mesh->GetRefSkeleton(), Error); }
	else { Error = TEXT("Live Body Mesh not set"); }
}

void FMangoMotionLiveLinkSource::OnData(const FArrayReaderPtr& Data, const FIPv4Endpoint&)
{
	const FUTF8ToTCHAR Text((const ANSICHAR*)Data->GetData(), Data->Num());
	TSharedPtr<FJsonObject> Obj;
	if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(FString(Text.Length(), Text.Get())), Obj) || !Obj.IsValid()) { return; }
	FPacket Packet;
	Packet.WorldTime = FPlatformTime::Seconds();
	FString Type;
	Obj->TryGetStringField(TEXT("type"), Type);
	Packet.bBody = Type == TEXT("body");
	if (Packet.bBody ? FMangoMotionTake::ParseBody(Obj, Packet.Body) : (Type == TEXT("face") && FMangoMotionTake::ParseFace(Obj, Packet.Face)))
	{
		Queue.Enqueue(MoveTemp(Packet));
	}
}

void FMangoMotionLiveLinkSource::Update()
{
	FPacket Packet;
	while (Queue.Dequeue(Packet))
	{
		LastPacket = Packet.WorldTime;
		if (Packet.bBody) { PushBody(Packet.Body, Packet.WorldTime); }
		else { PushFace(Packet.Face, Packet.WorldTime); }
	}
}

void FMangoMotionLiveLinkSource::PushBody(const FMangoMotionBodyFrame& Frame, double WorldTime)
{
	if (SolverMesh != GetDefault<UMangoMotionSettings>()->LiveBodyMesh.ToSoftObjectPath()) { InitSolver(); }
	if (!Solver.IsValid() || !Frame.bValid) { return; }
	// A pause means a new session, possibly with another performer.
	if (WorldTime - LastBody > 2.0) { CalibrationFrames.Reset(); }
	LastBody = WorldTime;
	const FLiveLinkSubjectKey Key(SourceGuid, BodySubject);
	// Measure the performer over roughly the first two seconds, then keep proportions fixed.
	if (CalibrationFrames.Num() < 60)
	{
		if (CalibrationFrames.IsEmpty())
		{
			FLiveLinkStaticDataStruct Static(FLiveLinkSkeletonStaticData::StaticStruct());
			FLiveLinkSkeletonStaticData& S = *Static.Cast<FLiveLinkSkeletonStaticData>();
			S.SetBoneNames(Solver.GetBoneNames());
			S.SetBoneParents(Solver.GetParents());
			Client->PushSubjectStaticData_AnyThread(Key, ULiveLinkAnimationRole::StaticClass(), MoveTemp(Static));
		}
		CalibrationFrames.Add(Frame);
		Calibration = FMangoMotionCalibration::Measure(CalibrationFrames);
	}
	FLiveLinkFrameDataStruct Data(FLiveLinkAnimationFrameData::StaticStruct());
	FLiveLinkAnimationFrameData& F = *Data.Cast<FLiveLinkAnimationFrameData>();
	F.WorldTime = WorldTime;
	Solver.Solve(Frame, Calibration, false, F.Transforms);
	Client->PushSubjectFrameData_AnyThread(Key, MoveTemp(Data));
}

void FMangoMotionLiveLinkSource::PushFace(const FMangoMotionFaceFrame& Frame, double WorldTime)
{
	const FLiveLinkSubjectKey Key(SourceGuid, FaceSubject);
	if (!bFaceStaticSent)
	{
		FLiveLinkStaticDataStruct Static(FLiveLinkBaseStaticData::StaticStruct());
		FLiveLinkBaseStaticData& S = *Static.Cast<FLiveLinkBaseStaticData>();
		for (const FString& N : MangoMotion::FaceCurveNames()) { S.PropertyNames.Add(FName(N)); }
		S.PropertyNames.Append({ TEXT("HeadControlSwitch"), TEXT("HeadYaw"), TEXT("HeadPitch"), TEXT("HeadRoll") });
		// MetaHuman control curves too, so a MetaHuman face reacts exactly like the baked animation.
		TMap<FName, float> Controls;
		MangoMotion::ArkitToMetaHuman({}, {}, Controls);
		Controls.Add(TEXT("CTRL_expressions_mouthUp"), 0.f);
		Controls.GetKeys(ControlNames);
		S.PropertyNames.Append(ControlNames);
		Client->PushSubjectStaticData_AnyThread(Key, ULiveLinkBasicRole::StaticClass(), MoveTemp(Static));
		bFaceStaticSent = true;
	}
	if (!Frame.bValid) { return; }
	FLiveLinkFrameDataStruct Data(FLiveLinkBaseFrameData::StaticStruct());
	FLiveLinkBaseFrameData& F = *Data.Cast<FLiveLinkBaseFrameData>();
	F.WorldTime = WorldTime;
	F.PropertyValues = Frame.Weights;
	// Degrees plus a switch, the convention of Epic's own MetaHuman Live Link sources.
	F.PropertyValues.Append({ GetDefault<UMangoMotionSettings>()->bLiveHeadRotation ? 1.f : 0.f, MangoMotion::HeadYawCurve(Frame.Head), MangoMotion::HeadPitchCurve(Frame.Head), MangoMotion::HeadRollCurve(Frame.Head) });
	TMap<FName, float> Controls;
	MangoMotion::ArkitToMetaHuman(MangoMotion::FaceCurveNames(), Frame.Weights, Controls);
	for (const FName& N : ControlNames) { F.PropertyValues.Add(Controls.FindRef(N)); }
	Client->PushSubjectFrameData_AnyThread(Key, MoveTemp(Data));
}

void FMangoMotionLiveLinkSource::Close()
{
	Receiver.Reset();
	if (Socket)
	{
		Socket->Close();
		ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM)->DestroySocket(Socket);
		Socket = nullptr;
	}
}

bool FMangoMotionLiveLinkSource::IsSourceStillValid() const { return Socket != nullptr; }
bool FMangoMotionLiveLinkSource::RequestSourceShutdown() { Close(); return true; }
FText FMangoMotionLiveLinkSource::GetSourceType() const { return LOCTEXT("Type", "Mango Motion video/webcam"); }
FText FMangoMotionLiveLinkSource::GetSourceMachineName() const { return FText::FromString(FString::Printf(TEXT("127.0.0.1:%d"), Port)); }
FText FMangoMotionLiveLinkSource::GetSourceStatus() const
{
	if (!Error.IsEmpty()) { return FText::FromString(Error); }
	return FPlatformTime::Seconds() - LastPacket < 1.0 ? LOCTEXT("Active", "Active") : LOCTEXT("Waiting", "Waiting for tracker");
}

FText UMangoMotionLiveLinkSourceFactory::GetSourceDisplayName() const { return LOCTEXT("Factory", "Mango Motion (video/webcam)"); }
FText UMangoMotionLiveLinkSourceFactory::GetSourceTooltip() const { return LOCTEXT("FactoryTip", "Body and face from the Mango Motion tracker"); }
TSharedPtr<ILiveLinkSource> UMangoMotionLiveLinkSourceFactory::CreateSource(const FString& ConnectionString) const
{
	const int32 P = FCString::Atoi(*ConnectionString);
	return MakeShared<FMangoMotionLiveLinkSource>(P > 0 ? P : GetDefault<UMangoMotionSettings>()->LivePort);
}

#undef LOCTEXT_NAMESPACE
