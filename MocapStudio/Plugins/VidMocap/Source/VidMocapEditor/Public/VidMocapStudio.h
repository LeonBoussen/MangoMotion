#pragma once

#include "EditorSubsystem.h"
#include "Containers/Ticker.h"
#include "VidMocapStudio.generated.h"

struct FSlateBrush;
struct FSlateDynamicImageBrush;

UENUM(BlueprintType)
enum class EVidMocapStudioPhase : uint8 { Off, Starting, Ready, Countdown, Recording, Uploading, Stopping };

/** One camera as the studio server reports it, see docs/MULTICAM.md. */
USTRUCT(BlueprintType)
struct VIDMOCAPEDITOR_API FVidMocapCamera
{
	GENERATED_BODY()
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") FString Id;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") FString Label;
	/** phone, usb or file */
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") FString Type;
	/** body or face (close-up) */
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") FString Role = TEXT("body");
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") bool bConnected = false;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") bool bReady = false;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") bool bRecording = false;
	/** 0..1, or -1 when unknown */
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") float Battery = -1.f;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") int32 Width = 0;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") int32 Height = 0;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") float Fps = 0.f;
	/** Clock uncertainty in milliseconds, or -1 when unknown */
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") float SyncMs = -1.f;
	/** Part of the recording that has arrived, 0..1 */
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") float Upload = 1.f;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") FString Error;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") FString Thumb;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") TArray<FString> Warnings;

	/** The one thing the user should know about this camera now, in plain English. Empty when all is well. */
	FString Warning() const;
};

USTRUCT(BlueprintType)
struct VIDMOCAPEDITOR_API FVidMocapStudioState
{
	GENERATED_BODY()
	/** idle, countdown, recording or finishing (footage still arrives) */
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") FString Phase = TEXT("idle");
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") bool bRecording = false;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") float Countdown = 0.f;
	/** Problems of this PC, such as a full disk */
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") TArray<FString> Notices;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") FString Session;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") FString JoinUrl;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") float Elapsed = 0.f;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") TArray<FVidMocapCamera> Cameras;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") FString LastName;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") FString LastPath;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") bool bLastComplete = false;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") TArray<FString> LastWarnings;

	/** Reads the answer of GET /api/state. Unknown and null fields keep their defaults. */
	static bool Parse(const FString& Json, FVidMocapStudioState& Out);
	/** Empty when recording can start, else what to do first. */
	FString WhyNotRecord() const;
	/** Slowest upload, 0..1 */
	float UploadProgress() const;
	const FVidMocapCamera* Find(const FString& Id) const { return Cameras.FindByPredicate([&Id](const FVidMocapCamera& C) { return C.Id == Id; }); }
};

USTRUCT(BlueprintType)
struct FVidMocapUsbDevice
{
	GENERATED_BODY()
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") int32 Index = 0;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") FString Name;
	UPROPERTY(BlueprintReadOnly, Category="VidMocap") bool bEnabled = false;
};

DECLARE_MULTICAST_DELEGATE_OneParam(FOnVidMocapSessionReady, const FString& /*SessionPath*/);

/** Runs the multi-camera server (`vidmocap studio`): phones join it by QR code, and it records all cameras together. */
UCLASS()
class VIDMOCAPEDITOR_API UVidMocapStudioSubsystem : public UEditorSubsystem
{
	GENERATED_BODY()
public:
	virtual void Deinitialize() override;

	/** Start the server. Returns at once; the phase goes from Starting to Ready. */
	UFUNCTION(BlueprintCallable, Category="VidMocap|Studio") bool StartStudio();
	UFUNCTION(BlueprintCallable, Category="VidMocap|Studio") bool StopStudio();

	/** Record all cameras after a countdown. HeightCm 0 = unknown. Name becomes the session folder. */
	UFUNCTION(BlueprintCallable, Category="VidMocap|Studio") bool StartRecording(const FString& Name, float HeightCm = 0.f, float CountdownSeconds = 0.f);
	/** Stop recording, or cancel the countdown. Wait for phase Ready: until then the phones still send footage. */
	UFUNCTION(BlueprintCallable, Category="VidMocap|Studio") bool StopRecording();

	/** Role is body, or face for a close-up camera. */
	UFUNCTION(BlueprintCallable, Category="VidMocap|Studio") bool SetCamera(const FString& Id, const FString& Label, const FString& Role);
	UFUNCTION(BlueprintCallable, Category="VidMocap|Studio") bool RemoveCamera(const FString& Id);
	UFUNCTION(BlueprintCallable, Category="VidMocap|Studio") bool SetUsbCamera(int32 Index, bool bEnabled);
	UFUNCTION(BlueprintCallable, Category="VidMocap|Studio") bool RefreshUsbCameras();
	/** The same controls as a web page on this PC. */
	UFUNCTION(BlueprintCallable, Category="VidMocap|Studio") void OpenOperatorPage();

	UFUNCTION(BlueprintPure, Category="VidMocap|Studio") EVidMocapStudioPhase GetPhase() const;
	/** One plain English line: what is going on, or what went wrong. */
	UFUNCTION(BlueprintPure, Category="VidMocap|Studio") FString GetStatus() const;
	/** Last thing that failed; empty after the next successful action. */
	UFUNCTION(BlueprintPure, Category="VidMocap|Studio") FString GetError() const { return Error; }
	UFUNCTION(BlueprintPure, Category="VidMocap|Studio") FVidMocapStudioState GetState() const { return State; }
	UFUNCTION(BlueprintPure, Category="VidMocap|Studio") TArray<FVidMocapUsbDevice> GetUsbCameras() const { return Usb; }
	UFUNCTION(BlueprintPure, Category="VidMocap|Studio") float GetElapsed() const;
	UFUNCTION(BlueprintPure, Category="VidMocap|Studio") float GetCountdown() const;
	/** Folder of the last recording of this studio run, set when its footage has arrived. See LastWarnings for what is missing. */
	UFUNCTION(BlueprintPure, Category="VidMocap|Studio") FString GetSessionPath() const { return SessionPath; }

	const FVidMocapStudioState& PeekState() const { return State; }
	const FSlateBrush* GetQrBrush() const { return FindBrush(TEXT("qr")); }
	const FSlateBrush* GetThumbBrush(const FString& Id) const { return FindBrush(TEXT("thumb/") + Id); }
	FOnVidMocapSessionReady OnSessionReady;

	/** Reads the {"event":"studio"} line. The control address must be on this PC. */
	static bool ParseReady(const FString& Line, FString& OutControl, FString& OutToken, FString& OutOperatorUrl, FString& OutJoinUrl);
	/** Reads {"ok":..,"error":".."}. */
	static bool ParseReply(const FString& Json, FString& OutError);

private:
	using FReply = TFunction<void(bool bOk, const TArray<uint8>& Body)>;
	bool Tick(float);
	void HandleLine(const FString& Line);
	void Request(const TCHAR* Verb, const FString& Path, const FString& Body, FReply Done);
	/** POST whose {"ok":false} ends up in Error. */
	void Post(const FString& Path, const TSharedRef<class FJsonObject>& Body, TFunction<void(bool)> Done = nullptr);
	void Poll();
	void Apply(FVidMocapStudioState&& New, double SentAt);
	void FetchImage(const FString& Key, const FString& Path);
	const FSlateBrush* FindBrush(const FString& Key) const;
	bool NeedServer();
	void Fail(const FString& Message);
	void Clear();

	TSharedPtr<class FVidMocapProcess> Process;
	FTSTicker::FDelegateHandle Ticker;
	FVidMocapStudioState State;
	TArray<FVidMocapUsbDevice> Usb;
	FString Control, Token, OperatorUrl, StopFile, Error, SessionPath, EventError;
	/** Current and previous picture; the previous one may still be in use by the renderer. */
	struct FPicture { TSharedPtr<FSlateDynamicImageBrush> Now, Before; bool bBusy = false; };
	TMap<FString, FPicture> Pictures;
	double Started = 0.0, LastPoll = 0.0, LastAnswer = 0.0, LastThumbs = 0.0, StateTime = 0.0;
	double StopRequested = 0.0, StartAnswered = 0.0, StopAnswered = 0.0;
	int32 Generation = 0, LastBeep = 0;
	bool bPolling = false, bStartSent = false, bStopSent = false, bHasFootage = false, bSessionComplete = false;
};
