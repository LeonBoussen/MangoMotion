#pragma once

#include "CoreMinimal.h"
#include "ILiveLinkSource.h"
#include "LiveLinkSourceFactory.h"
#include "Containers/Queue.h"
#include "Common/UdpSocketReceiver.h"
#include "VidMocapSolver.h"
#include "VidMocapLiveLinkSource.generated.h"

/** Receives tracker datagrams on loopback and publishes "VidMocapBody" (animation) and "VidMocapFace" (ARKit curves). */
class VIDMOCAP_API FVidMocapLiveLinkSource : public ILiveLinkSource
{
public:
	static const FName BodySubject;
	static const FName FaceSubject;

	explicit FVidMocapLiveLinkSource(int32 InPort);
	virtual ~FVidMocapLiveLinkSource();

	virtual void ReceiveClient(ILiveLinkClient* InClient, FGuid InSourceGuid) override;
	virtual void Update() override;
	virtual bool IsSourceStillValid() const override;
	virtual bool RequestSourceShutdown() override;
	virtual FText GetSourceType() const override;
	virtual FText GetSourceMachineName() const override;
	virtual FText GetSourceStatus() const override;

private:
	void OnData(const FArrayReaderPtr& Data, const struct FIPv4Endpoint& From);
	void PushBody(const FVidMocapBodyFrame& Frame, double WorldTime);
	void PushFace(const FVidMocapFaceFrame& Frame, double WorldTime);
	void Close();
	void InitSolver();

	struct FPacket { bool bBody = false; double WorldTime = 0.0; FVidMocapBodyFrame Body; FVidMocapFaceFrame Face; };
	TQueue<FPacket, EQueueMode::Spsc> Queue;
	TUniquePtr<FUdpSocketReceiver> Receiver;
	class FSocket* Socket = nullptr;
	ILiveLinkClient* Client = nullptr;
	FGuid SourceGuid;
	int32 Port;
	double LastPacket = 0.0;
	FVidMocapSolver Solver;
	FString Error;
	FSoftObjectPath SolverMesh;
	double LastBody = 0.0;
	TArray<FVidMocapBodyFrame> CalibrationFrames;
	FVidMocapCalibration Calibration;
	TArray<FName> ControlNames;
	bool bFaceStaticSent = false;
};

UCLASS()
class VIDMOCAP_API UVidMocapLiveLinkSourceFactory : public ULiveLinkSourceFactory
{
	GENERATED_BODY()
public:
	virtual FText GetSourceDisplayName() const override;
	virtual FText GetSourceTooltip() const override;
	virtual EMenuType GetMenuType() const override { return EMenuType::MenuEntry; }
	virtual TSharedPtr<ILiveLinkSource> CreateSource(const FString& ConnectionString) const override;
};
