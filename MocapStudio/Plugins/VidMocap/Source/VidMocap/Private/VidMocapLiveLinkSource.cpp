#include "VidMocapLiveLinkSource.h"
#include "VidMocapSettings.h"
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

#define LOCTEXT_NAMESPACE "VidMocap"

const FName FVidMocapLiveLinkSource::BodySubject(TEXT("VidMocapBody"));
const FName FVidMocapLiveLinkSource::FaceSubject(TEXT("VidMocapFace"));

FVidMocapLiveLinkSource::FVidMocapLiveLinkSource(int32 InPort) : Port(InPort) {}
FVidMocapLiveLinkSource::~FVidMocapLiveLinkSource() { Close(); }

void FVidMocapLiveLinkSource::ReceiveClient(ILiveLinkClient* InClient, FGuid InSourceGuid)
{
	Client = InClient;
	SourceGuid = InSourceGuid;

	InitSolver();

	// Loopback only: nothing from the network can reach this.
	Socket = FUdpSocketBuilder(TEXT("VidMocapLive")).AsNonBlocking().BoundToEndpoint(FIPv4Endpoint(FIPv4Address(127, 0, 0, 1), (uint16)Port)).WithReceiveBufferSize(1 << 20).Build();
	if (!Socket) { Error = FString::Printf(TEXT("Port %d is in use"), Port); return; }
	Receiver = MakeUnique<FUdpSocketReceiver>(Socket, FTimespan::FromMilliseconds(5), TEXT("VidMocapLiveRecv"));
	Receiver->OnDataReceived().BindRaw(this, &FVidMocapLiveLinkSource::OnData);
	Receiver->Start();
}

void FVidMocapLiveLinkSource::InitSolver()
{
	const TSoftObjectPtr<USkeletalMesh>& Setting = GetDefault<UVidMocapSettings>()->LiveBodyMesh;
	SolverMesh = Setting.ToSoftObjectPath();
	Solver = FVidMocapSolver();
	CalibrationFrames.Reset();
	Error.Reset();
	if (USkeletalMesh* Mesh = Setting.LoadSynchronous()) { Solver.Init(Mesh->GetRefSkeleton(), Error); }
	else { Error = TEXT("Live Body Mesh not set"); }
}

void FVidMocapLiveLinkSource::OnData(const FArrayReaderPtr& Data, const FIPv4Endpoint&)
{
	const FUTF8ToTCHAR Text((const ANSICHAR*)Data->GetData(), Data->Num());
	TSharedPtr<FJsonObject> Obj;
	if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(FString(Text.Length(), Text.Get())), Obj) || !Obj.IsValid()) { return; }
	FPacket Packet;
	Packet.WorldTime = FPlatformTime::Seconds();
	FString Type;
	Obj->TryGetStringField(TEXT("type"), Type);
	Packet.bBody = Type == TEXT("body");
	if (Packet.bBody ? FVidMocapTake::ParseBody(Obj, Packet.Body) : (Type == TEXT("face") && FVidMocapTake::ParseFace(Obj, Packet.Face)))
	{
		Queue.Enqueue(MoveTemp(Packet));
	}
}

void FVidMocapLiveLinkSource::Update()
{
	FPacket Packet;
	while (Queue.Dequeue(Packet))
	{
		LastPacket = Packet.WorldTime;
		if (Packet.bBody) { PushBody(Packet.Body, Packet.WorldTime); }
		else { PushFace(Packet.Face, Packet.WorldTime); }
	}
}

void FVidMocapLiveLinkSource::PushBody(const FVidMocapBodyFrame& Frame, double WorldTime)
{
	if (SolverMesh != GetDefault<UVidMocapSettings>()->LiveBodyMesh.ToSoftObjectPath()) { InitSolver(); }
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
		Calibration = FVidMocapCalibration::Measure(CalibrationFrames);
	}
	FLiveLinkFrameDataStruct Data(FLiveLinkAnimationFrameData::StaticStruct());
	FLiveLinkAnimationFrameData& F = *Data.Cast<FLiveLinkAnimationFrameData>();
	F.WorldTime = WorldTime;
	Solver.Solve(Frame, Calibration, false, F.Transforms);
	Client->PushSubjectFrameData_AnyThread(Key, MoveTemp(Data));
}

void FVidMocapLiveLinkSource::PushFace(const FVidMocapFaceFrame& Frame, double WorldTime)
{
	const FLiveLinkSubjectKey Key(SourceGuid, FaceSubject);
	if (!bFaceStaticSent)
	{
		FLiveLinkStaticDataStruct Static(FLiveLinkBaseStaticData::StaticStruct());
		FLiveLinkBaseStaticData& S = *Static.Cast<FLiveLinkBaseStaticData>();
		for (const FString& N : VidMocap::FaceCurveNames()) { S.PropertyNames.Add(FName(N)); }
		S.PropertyNames.Append({ TEXT("HeadControlSwitch"), TEXT("HeadYaw"), TEXT("HeadPitch"), TEXT("HeadRoll") });
		// MetaHuman control curves too, so a MetaHuman face reacts exactly like the baked animation.
		TMap<FName, float> Controls;
		VidMocap::ArkitToMetaHuman({}, {}, Controls);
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
	F.PropertyValues.Append({ GetDefault<UVidMocapSettings>()->bLiveHeadRotation ? 1.f : 0.f, VidMocap::HeadYawCurve(Frame.Head), VidMocap::HeadPitchCurve(Frame.Head), VidMocap::HeadRollCurve(Frame.Head) });
	TMap<FName, float> Controls;
	VidMocap::ArkitToMetaHuman(VidMocap::FaceCurveNames(), Frame.Weights, Controls);
	for (const FName& N : ControlNames) { F.PropertyValues.Add(Controls.FindRef(N)); }
	Client->PushSubjectFrameData_AnyThread(Key, MoveTemp(Data));
}

void FVidMocapLiveLinkSource::Close()
{
	Receiver.Reset();
	if (Socket)
	{
		Socket->Close();
		ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM)->DestroySocket(Socket);
		Socket = nullptr;
	}
}

bool FVidMocapLiveLinkSource::IsSourceStillValid() const { return Socket != nullptr; }
bool FVidMocapLiveLinkSource::RequestSourceShutdown() { Close(); return true; }
FText FVidMocapLiveLinkSource::GetSourceType() const { return LOCTEXT("Type", "VidMocap video/webcam"); }
FText FVidMocapLiveLinkSource::GetSourceMachineName() const { return FText::FromString(FString::Printf(TEXT("127.0.0.1:%d"), Port)); }
FText FVidMocapLiveLinkSource::GetSourceStatus() const
{
	if (!Error.IsEmpty()) { return FText::FromString(Error); }
	return FPlatformTime::Seconds() - LastPacket < 1.0 ? LOCTEXT("Active", "Active") : LOCTEXT("Waiting", "Waiting for tracker");
}

FText UVidMocapLiveLinkSourceFactory::GetSourceDisplayName() const { return LOCTEXT("Factory", "VidMocap (video/webcam)"); }
FText UVidMocapLiveLinkSourceFactory::GetSourceTooltip() const { return LOCTEXT("FactoryTip", "Body and face from the VidMocap tracker"); }
TSharedPtr<ILiveLinkSource> UVidMocapLiveLinkSourceFactory::CreateSource(const FString& ConnectionString) const
{
	const int32 P = FCString::Atoi(*ConnectionString);
	return MakeShared<FVidMocapLiveLinkSource>(P > 0 ? P : GetDefault<UVidMocapSettings>()->LivePort);
}

IMPLEMENT_MODULE(FDefaultModuleImpl, VidMocap)
#undef LOCTEXT_NAMESPACE
