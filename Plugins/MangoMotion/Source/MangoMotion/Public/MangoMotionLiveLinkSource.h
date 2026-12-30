// Copyright 2026 Leon Boussen. All Rights Reserved.
#pragma once

#include "CoreMinimal.h"
#include "ILiveLinkSource.h"
#include "LiveLinkSourceFactory.h"
#include "Containers/Queue.h"
#include "Common/UdpSocketReceiver.h"
#include "MangoMotionSolver.h"
#include "MangoMotionLiveLinkSource.generated.h"

/** Receives tracker datagrams on loopback and publishes "MangoMotionBody" (animation) and "MangoMotionFace" (ARKit curves). */
class MANGOMOTION_API FMangoMotionLiveLinkSource : public ILiveLinkSource
{
public:
	static const FName BodySubject;
	static const FName FaceSubject;

	explicit FMangoMotionLiveLinkSource(int32 InPort);
	virtual ~FMangoMotionLiveLinkSource();

	virtual void ReceiveClient(ILiveLinkClient* InClient, FGuid InSourceGuid) override;
	virtual void Update() override;
	virtual bool IsSourceStillValid() const override;
	virtual bool RequestSourceShutdown() override;
	virtual FText GetSourceType() const override;
	virtual FText GetSourceMachineName() const override;
	virtual FText GetSourceStatus() const override;

private:
	void OnData(const FArrayReaderPtr& Data, const struct FIPv4Endpoint& From);
	void PushBody(const FMangoMotionBodyFrame& Frame, double WorldTime);
	void PushFace(const FMangoMotionFaceFrame& Frame, double WorldTime);
	void Close();
	void InitSolver();

	struct FPacket { bool bBody = false; double WorldTime = 0.0; FMangoMotionBodyFrame Body; FMangoMotionFaceFrame Face; };
	TQueue<FPacket, EQueueMode::Spsc> Queue;
	TUniquePtr<FUdpSocketReceiver> Receiver;
	class FSocket* Socket = nullptr;
	ILiveLinkClient* Client = nullptr;
	FGuid SourceGuid;
	int32 Port;
	double LastPacket = 0.0;
	FMangoMotionSolver Solver;
	FString Error;
	FSoftObjectPath SolverMesh;
	double LastBody = 0.0;
	TArray<FMangoMotionBodyFrame> CalibrationFrames;
	FMangoMotionCalibration Calibration;
	TArray<FName> ControlNames;
	bool bFaceStaticSent = false;
};

UCLASS()
class MANGOMOTION_API UMangoMotionLiveLinkSourceFactory : public ULiveLinkSourceFactory
{
	GENERATED_BODY()
public:
	virtual FText GetSourceDisplayName() const override;
	virtual FText GetSourceTooltip() const override;
	virtual EMenuType GetMenuType() const override { return EMenuType::MenuEntry; }
	virtual TSharedPtr<ILiveLinkSource> CreateSource(const FString& ConnectionString) const override;
};
