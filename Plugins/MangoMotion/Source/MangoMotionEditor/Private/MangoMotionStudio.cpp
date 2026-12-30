// Copyright 2026 Leon Boussen. All Rights Reserved.
#include "MangoMotionStudio.h"
#include "MangoMotionProcess.h"
#include "MangoMotionSettings.h"
#include "MangoMotionTracker.h"
#include "Brushes/SlateDynamicImageBrush.h"
#include "Dom/JsonObject.h"
#include "Editor.h"
#include "Framework/Application/SlateApplication.h"
#include "HAL/FileManager.h"
#include "HttpModule.h"
#include "ImageCore.h"
#include "ImageUtils.h"
#include "Interfaces/IHttpRequest.h"
#include "Interfaces/IHttpResponse.h"
#include "Misc/Paths.h"
#include "Policies/CondensedJsonPrintPolicy.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

namespace
{
	double Now() { return FPlatformTime::Seconds(); }
	FString ToText(const TArray<uint8>& Bytes)
	{
		const FUTF8ToTCHAR Text((const ANSICHAR*)Bytes.GetData(), Bytes.Num());
		return FString(Text.Length(), Text.Get());
	}
	/** Missing, null and nonsense numbers keep the default. */
	void ReadFloat(const FJsonObject& Obj, const TCHAR* Field, float& Out)
	{
		double V = 0.0;
		if (Obj.TryGetNumberField(Field, V) && FMath::IsFinite(V)) { Out = (float)V; }
	}
	void ReadObjects(const FJsonObject& Obj, const TCHAR* Field, TFunctionRef<void(const FJsonObject&)> Each)
	{
		const TArray<TSharedPtr<FJsonValue>>* List = nullptr;
		const TSharedPtr<FJsonObject>* Item = nullptr;
		if (Obj.TryGetArrayField(Field, List)) { for (const TSharedPtr<FJsonValue>& V : *List) { if (V.IsValid() && V->TryGetObject(Item)) { Each(**Item); } } }
	}
}

FString FMangoMotionCamera::Warning() const
{
	if (!Error.IsEmpty()) { return Error; }
	if (Warnings.Num()) { return FString::Join(Warnings, TEXT(" ")); }
	if (!bConnected) { return TEXT("Connection lost. Open the page on this phone again."); }
	if (!bReady && !bRecording) { return TEXT("Not ready yet. Allow the camera on this phone."); }
	return FString();
}

bool FMangoMotionStudioState::Parse(const FString& Json, FMangoMotionStudioState& Out)
{
	const TSharedPtr<FJsonObject> Obj = ParseObject(Json);
	if (!Obj || !Obj->HasField(TEXT("cameras"))) { return false; }
	Out = FMangoMotionStudioState();
	Obj->TryGetBoolField(TEXT("recording"), Out.bRecording);
	Obj->TryGetStringField(TEXT("session"), Out.Session);
	Obj->TryGetStringField(TEXT("join_url"), Out.JoinUrl);
	ReadFloat(*Obj, TEXT("elapsed"), Out.Elapsed);
	ReadFloat(*Obj, TEXT("countdown"), Out.Countdown);
	Obj->TryGetStringArrayField(TEXT("notices"), Out.Notices);
	ReadObjects(*Obj, TEXT("cameras"), [&Out](const FJsonObject& C)
	{
		FMangoMotionCamera Cam;
		if (!C.TryGetStringField(TEXT("id"), Cam.Id) || Cam.Id.IsEmpty() || Out.Find(Cam.Id)) { return; }
		C.TryGetStringField(TEXT("label"), Cam.Label);
		C.TryGetStringField(TEXT("type"), Cam.Type);
		C.TryGetStringField(TEXT("role"), Cam.Role);
		C.TryGetStringField(TEXT("error"), Cam.Error);
		C.TryGetStringField(TEXT("thumb"), Cam.Thumb);
		C.TryGetStringArrayField(TEXT("warnings"), Cam.Warnings);
		C.TryGetBoolField(TEXT("connected"), Cam.bConnected);
		C.TryGetBoolField(TEXT("ready"), Cam.bReady);
		C.TryGetBoolField(TEXT("recording"), Cam.bRecording);
		C.TryGetNumberField(TEXT("width"), Cam.Width);
		C.TryGetNumberField(TEXT("height"), Cam.Height);
		ReadFloat(C, TEXT("battery"), Cam.Battery);
		ReadFloat(C, TEXT("fps"), Cam.Fps);
		ReadFloat(C, TEXT("sync_ms"), Cam.SyncMs);
		ReadFloat(C, TEXT("upload"), Cam.Upload);
		if (Cam.Label.IsEmpty()) { Cam.Label = Cam.Id; }
		Out.Cameras.Add(MoveTemp(Cam));
	});
	const TSharedPtr<FJsonObject>* Last = nullptr;
	if (Obj->TryGetObjectField(TEXT("last_session"), Last))
	{
		(*Last)->TryGetStringField(TEXT("name"), Out.LastName);
		(*Last)->TryGetStringField(TEXT("path"), Out.LastPath);
		FPaths::NormalizeDirectoryName(Out.LastPath);
		(*Last)->TryGetBoolField(TEXT("complete"), Out.bLastComplete);
		(*Last)->TryGetStringArrayField(TEXT("warnings"), Out.LastWarnings);
	}
	if (!Obj->TryGetStringField(TEXT("phase"), Out.Phase)) { Out.Phase = Out.bRecording ? TEXT("recording") : !Out.LastPath.IsEmpty() && !Out.bLastComplete ? TEXT("finishing") : TEXT("idle"); }
	return true;
}

FString FMangoMotionStudioState::WhyNotRecord() const
{
	int32 Ready = 0;
	FString Waiting;
	for (const FMangoMotionCamera& C : Cameras)
	{
		if (!C.bConnected) { continue; }
		if (C.bReady) { ++Ready; }
		else { Waiting += (Waiting.IsEmpty() ? TEXT("") : TEXT(", ")) + C.Label; }
	}
	if (!Waiting.IsEmpty()) { return FString::Printf(TEXT("Not ready yet: %s. Allow the camera there, or remove it."), *Waiting); }
	return Ready ? FString() : FString(TEXT("Connect at least one camera first."));
}

float FMangoMotionStudioState::UploadProgress() const
{
	float Min = 1.f;
	for (const FMangoMotionCamera& C : Cameras) { Min = FMath::Min(Min, FMath::Clamp(C.Upload, 0.f, 1.f)); }
	return Min;
}

bool UMangoMotionStudioSubsystem::ParseReady(const FString& Line, FString& OutControl, FString& OutToken, FString& OutOperatorUrl, FString& OutJoinUrl)
{
	const TSharedPtr<FJsonObject> Obj = ParseObject(Line);
	FString Event;
	if (!Obj || !Obj->TryGetStringField(TEXT("event"), Event) || Event != TEXT("studio")) { return false; }
	if (!Obj->TryGetStringField(TEXT("control"), OutControl) || !Obj->TryGetStringField(TEXT("token"), OutToken) || OutToken.IsEmpty()) { return false; }
	Obj->TryGetStringField(TEXT("operator_url"), OutOperatorUrl);
	Obj->TryGetStringField(TEXT("join_url"), OutJoinUrl);
	OutControl.RemoveFromEnd(TEXT("/"));
	const FString Local = TEXT("http://127.0.0.1:");
	if (!OutOperatorUrl.StartsWith(Local)) { OutOperatorUrl.Reset(); }
	return OutControl.StartsWith(Local) && OutControl.Mid(Local.Len()).IsNumeric();
}

bool UMangoMotionStudioSubsystem::ParseReply(const FString& Json, FString& OutError)
{
	OutError.Reset();
	const TSharedPtr<FJsonObject> Obj = ParseObject(Json);
	bool bOk = false;
	if (Obj && Obj->TryGetBoolField(TEXT("ok"), bOk) && bOk) { return true; }
	if (!Obj || !Obj->TryGetStringField(TEXT("error"), OutError) || OutError.IsEmpty()) { OutError = TEXT("The camera server refused, without saying why."); }
	return false;
}

bool UMangoMotionStudioSubsystem::StartStudio()
{
	if (Process)
	{
		if (StopRequested > 0.0) { Error = TEXT("The cameras are still turning off, try again in a moment."); return false; }
		return true;
	}
	Clear();
	Error.Reset(); EventError.Reset();
	IFileManager::Get().MakeDirectory(*UMangoMotionTrackerSubsystem::GetTakesDirectory(), true);
	StopFile = FMangoMotionProcess::NewStopFile();
	Process = MakeShared<FMangoMotionProcess>();
	FString Why, Args = FString::Printf(TEXT("studio --takes-dir \"%s\" --stop-file \"%s\""), *UMangoMotionTrackerSubsystem::GetTakesDirectory(), *StopFile);
	const FString Address = GetDefault<UMangoMotionSettings>()->PhoneNetworkAddress.TrimStartAndEnd();
	if (!Address.IsEmpty() && FMangoMotionProcess::IsSafeArg(Address)) { Args += FString::Printf(TEXT(" --host \"%s\""), *Address); }
	if (!Process->Start(Args, Why))
	{
		Process.Reset();
		Fail(Why);
		return false;
	}
	Started = Now();
	Ticker = FTSTicker::GetCoreTicker().AddTicker(FTickerDelegate::CreateUObject(this, &UMangoMotionStudioSubsystem::Tick), 0.1f);
	return true;
}

bool UMangoMotionStudioSubsystem::StopStudio()
{
	if (!Process || StopRequested > 0.0) { return true; }
	const EMangoMotionStudioPhase Phase = GetPhase();
	if (Phase == EMangoMotionStudioPhase::Recording || Phase == EMangoMotionStudioPhase::Countdown) { Error = TEXT("Stop the recording first."); return false; }
	StopRequested = Now();
	delete IFileManager::Get().CreateFileWriter(*StopFile);
	if (!Control.IsEmpty()) { Request(TEXT("POST"), TEXT("/api/shutdown"), TEXT("{}"), nullptr); }
	return true;
}

bool UMangoMotionStudioSubsystem::NeedServer()
{
	if (Process && !Control.IsEmpty() && StopRequested == 0.0) { return true; }
	Error = Process ? TEXT("The cameras are not ready yet, try again in a moment.") : TEXT("Turn the cameras on first (Set up cameras).");
	return false;
}

bool UMangoMotionStudioSubsystem::StartRecording(const FString& Name, float HeightCm, float CountdownSeconds)
{
	if (!NeedServer()) { return false; }
	const EMangoMotionStudioPhase Phase = GetPhase();
	if (Phase == EMangoMotionStudioPhase::Uploading) { Error = TEXT("The last recording is still arriving, wait a moment."); return false; }
	if (Phase != EMangoMotionStudioPhase::Ready) { Error = TEXT("Already recording."); return false; }
	const FString Clean = FPaths::MakeValidFileName(Name.TrimStartAndEnd().Replace(TEXT(" "), TEXT("_")), TEXT('_'));
	if (Clean.IsEmpty()) { Error = TEXT("Type a scene name first."); return false; }
	if (HeightCm != 0.f && !(HeightCm >= 40.f && HeightCm <= 300.f)) { Error = TEXT("The height is in centimetres, between 40 and 300."); return false; }
	Error = State.WhyNotRecord();
	if (!Error.IsEmpty()) { return false; }
	LastBeep = 0;
	StartAnswered = 0.0;
	bStartSent = true;
	SessionPath.Reset();
	// The server counts down, so that the phones show it as well.
	TSharedRef<FJsonObject> Body = MakeShared<FJsonObject>();
	Body->SetStringField(TEXT("name"), Clean);
	Body->SetNumberField(TEXT("countdown"), FMath::Clamp(CountdownSeconds, 0.f, 60.f));
	if (HeightCm > 0.f) { Body->SetNumberField(TEXT("height_cm"), HeightCm); }
	else { Body->SetField(TEXT("height_cm"), MakeShared<FJsonValueNull>()); }
	Post(TEXT("/api/record/start"), Body, [this](bool bOk) { if (bOk) { StartAnswered = Now(); } else { bStartSent = false; } });
	return true;
}

bool UMangoMotionStudioSubsystem::StopRecording()
{
	if (!NeedServer()) { return false; }
	const EMangoMotionStudioPhase Phase = GetPhase();
	if (Phase != EMangoMotionStudioPhase::Recording && Phase != EMangoMotionStudioPhase::Countdown) { Error = TEXT("Nothing is recording."); return false; }
	bStopSent = true;
	StopAnswered = 0.0;
	Post(TEXT("/api/record/stop"), MakeShared<FJsonObject>(), [this](bool bOk) { if (bOk) { StopAnswered = Now(); } else { bStopSent = false; } });
	return true;
}

bool UMangoMotionStudioSubsystem::SetCamera(const FString& Id, const FString& Label, const FString& Role)
{
	if (!NeedServer()) { return false; }
	FMangoMotionCamera* Cam = State.Cameras.FindByPredicate([&Id](const FMangoMotionCamera& C) { return C.Id == Id; });
	if (!Cam) { Error = FString::Printf(TEXT("There is no camera %s."), *Id); return false; }
	if (Role != TEXT("body") && Role != TEXT("face")) { Error = TEXT("A camera films the body or the face."); return false; }
	Cam->Role = Role;
	if (!Label.TrimStartAndEnd().IsEmpty()) { Cam->Label = Label.TrimStartAndEnd().Left(60); }
	TSharedRef<FJsonObject> Body = MakeShared<FJsonObject>();
	Body->SetStringField(TEXT("id"), Id);
	Body->SetStringField(TEXT("label"), Cam->Label);
	Body->SetStringField(TEXT("role"), Role);
	Post(TEXT("/api/camera"), Body);
	return true;
}

bool UMangoMotionStudioSubsystem::RemoveCamera(const FString& Id)
{
	if (!NeedServer()) { return false; }
	TSharedRef<FJsonObject> Body = MakeShared<FJsonObject>();
	Body->SetStringField(TEXT("id"), Id);
	Post(TEXT("/api/camera/remove"), Body);
	return true;
}

bool UMangoMotionStudioSubsystem::SetUsbCamera(int32 Index, bool bEnabled)
{
	if (!NeedServer()) { return false; }
	TSharedRef<FJsonObject> Body = MakeShared<FJsonObject>();
	Body->SetNumberField(TEXT("index"), Index);
	Body->SetBoolField(TEXT("enabled"), bEnabled);
	auto Mark = [this, Index](bool b) { for (FMangoMotionUsbDevice& D : Usb) { if (D.Index == Index) { D.bEnabled = b; } } };
	Mark(bEnabled);
	Post(TEXT("/api/usb"), Body, [Mark, bEnabled](bool bOk) { if (!bOk) { Mark(!bEnabled); } });
	return true;
}

bool UMangoMotionStudioSubsystem::RefreshUsbCameras()
{
	if (!NeedServer()) { return false; }
	Request(TEXT("GET"), TEXT("/api/usb"), FString(), [this](bool bOk, const TArray<uint8>& Data)
	{
		const TSharedPtr<FJsonObject> Obj = bOk ? ParseObject(ToText(Data)) : nullptr;
		if (!Obj) { return; }
		const TArray<FMangoMotionUsbDevice> Old = MoveTemp(Usb);
		Usb.Reset();
		ReadObjects(*Obj, TEXT("devices"), [this, &Old](const FJsonObject& D)
		{
			FMangoMotionUsbDevice Device;
			if (!D.TryGetNumberField(TEXT("index"), Device.Index)) { return; }
			D.TryGetStringField(TEXT("name"), Device.Name);
			const FMangoMotionUsbDevice* Was = Old.FindByPredicate([&Device](const FMangoMotionUsbDevice& O) { return O.Index == Device.Index; });
			Device.bEnabled = Was && Was->bEnabled;
			D.TryGetBoolField(TEXT("enabled"), Device.bEnabled);
			Usb.Add(Device);
		});
	});
	return true;
}

void UMangoMotionStudioSubsystem::OpenOperatorPage()
{
	if (NeedServer() && !OperatorUrl.IsEmpty()) { FPlatformProcess::LaunchURL(*OperatorUrl, nullptr, nullptr); }
}

EMangoMotionStudioPhase UMangoMotionStudioSubsystem::GetPhase() const
{
	if (!Process) { return EMangoMotionStudioPhase::Off; }
	if (StopRequested > 0.0) { return EMangoMotionStudioPhase::Stopping; }
	if (Control.IsEmpty()) { return EMangoMotionStudioPhase::Starting; }
	if (bStopSent || State.Phase == TEXT("finishing")) { return EMangoMotionStudioPhase::Uploading; }
	if (State.Phase == TEXT("recording")) { return EMangoMotionStudioPhase::Recording; }
	return bStartSent || State.Phase == TEXT("countdown") ? EMangoMotionStudioPhase::Countdown : EMangoMotionStudioPhase::Ready;
}

FString UMangoMotionStudioSubsystem::GetStatus() const
{
	const EMangoMotionStudioPhase Phase = GetPhase();
	if (Process && !Control.IsEmpty() && StopRequested == 0.0 && Now() - LastAnswer > 8.0) { return TEXT("The camera server does not answer. If this stays, turn the cameras off and on again."); }
	if (!Error.IsEmpty()) { return Error; }
	switch (Phase)
	{
	case EMangoMotionStudioPhase::Off: return TEXT("Cameras are off");
	case EMangoMotionStudioPhase::Starting: return TEXT("Starting the camera server...");
	case EMangoMotionStudioPhase::Stopping: return TEXT("Turning the cameras off...");
	case EMangoMotionStudioPhase::Countdown: return State.Phase != TEXT("countdown") ? FString(TEXT("Get ready...")) : FString::Printf(TEXT("Recording starts in %d..."), FMath::CeilToInt(GetCountdown()));
	case EMangoMotionStudioPhase::Recording: return TEXT("Recording");
	case EMangoMotionStudioPhase::Uploading:
		for (const FMangoMotionCamera& C : State.Cameras)
		{
			if (!C.bConnected && C.Upload < 1.f) { return FString::Printf(TEXT("Waiting for footage from %s. Open the page on that phone again."), *C.Label); }
		}
		if (bStopSent) { return TEXT("Stopping..."); }
		return FString::Printf(TEXT("Receiving footage from the phones, %d%%. Keep their pages open."), FMath::FloorToInt(State.UploadProgress() * 100.f));
	default: break;
	}
	if (State.Notices.Num()) { return FString::Join(State.Notices, TEXT(" ")); }
	const FString Why = State.WhyNotRecord();
	if (!Why.IsEmpty()) { return Why; }
	if (SessionPath.IsEmpty()) { return TEXT("Ready to record"); }
	return FString::Printf(TEXT("Recording %s is %s"), *FPaths::GetCleanFilename(SessionPath), bSessionComplete ? TEXT("complete") : TEXT("saved, but some footage is missing"));
}

float UMangoMotionStudioSubsystem::GetElapsed() const { return State.bRecording ? State.Elapsed + (float)FMath::Clamp(Now() - StateTime, 0.0, 2.0) : 0.f; }
float UMangoMotionStudioSubsystem::GetCountdown() const { return State.Phase == TEXT("countdown") ? (float)FMath::Max(0.0, State.Countdown - (Now() - StateTime)) : 0.f; }

void UMangoMotionStudioSubsystem::Request(const TCHAR* Verb, const FString& Path, const FString& Body, FReply Done)
{
	const TSharedRef<IHttpRequest, ESPMode::ThreadSafe> R = FHttpModule::Get().CreateRequest();
	R->SetVerb(Verb);
	R->SetURL(Control + Path);
	R->SetHeader(TEXT("X-MangoMotion-Token"), Token);
	R->SetTimeout(10.f);
	if (!Body.IsEmpty()) { R->SetHeader(TEXT("Content-Type"), TEXT("application/json")); R->SetContentAsString(Body); }
	R->OnProcessRequestComplete().BindLambda([Weak = TWeakObjectPtr<UMangoMotionStudioSubsystem>(this), Gen = Generation, Done = MoveTemp(Done)](FHttpRequestPtr, FHttpResponsePtr Response, bool bSent)
	{
		// A late answer from a server that has been stopped must not touch the new one.
		if (!Weak.IsValid() || Weak->Generation != Gen || !Done) { return; }
		static const TArray<uint8> Nothing;
		Done(bSent && Response.IsValid() && Response->GetResponseCode() == 200, Response.IsValid() ? Response->GetContent() : Nothing);
	});
	R->ProcessRequest();
}

void UMangoMotionStudioSubsystem::Post(const FString& Path, const TSharedRef<FJsonObject>& Body, TFunction<void(bool)> Done)
{
	FString Text;
	FJsonSerializer::Serialize(Body, TJsonWriterFactory<TCHAR, TCondensedJsonPrintPolicy<TCHAR>>::Create(&Text));
	Error.Reset();
	Request(TEXT("POST"), Path, Text, [this, Done = MoveTemp(Done)](bool, const TArray<uint8>& Data)
	{
		FString Why;
		const bool bOk = Data.Num() && ParseReply(ToText(Data), Why);
		if (!bOk) { Error = Data.Num() ? Why : FString(TEXT("The camera server did not answer.")); UE_LOG(LogMangoMotionTracker, Warning, TEXT("Studio: %s"), *Error); }
		if (Done) { Done(bOk); }
	});
}

void UMangoMotionStudioSubsystem::Poll()
{
	bPolling = true;
	LastPoll = Now();
	Request(TEXT("GET"), TEXT("/api/state"), FString(), [this, SentAt = LastPoll](bool bOk, const TArray<uint8>& Data)
	{
		bPolling = false;
		FMangoMotionStudioState New;
		if (bOk && FMangoMotionStudioState::Parse(ToText(Data), New)) { LastAnswer = Now(); Apply(MoveTemp(New), SentAt); }
	});
}

void UMangoMotionStudioSubsystem::Apply(FMangoMotionStudioState&& New, double SentAt)
{
	const bool bNewLink = New.JoinUrl != State.JoinUrl && !New.JoinUrl.IsEmpty();
	if (New.JoinUrl.IsEmpty()) { New.JoinUrl = State.JoinUrl; }
	State = MoveTemp(New);
	StateTime = Now();
	if (bNewLink) { FetchImage(TEXT("qr"), TEXT("/api/qr.png")); }
	if (bStartSent && StartAnswered > 0.0 && SentAt > StartAnswered) { bStartSent = false; }
	if (bStopSent && StopAnswered > 0.0 && SentAt > StopAnswered) { bStopSent = false; }
	// Watch the server's own phase: somebody may also press Record or Stop on the web page.
	if (State.Phase == TEXT("recording") || State.Phase == TEXT("finishing")) { bHasFootage = true; SessionPath.Reset(); return; }
	if (State.Phase != TEXT("idle") || bStopSent || bStartSent || State.LastPath.IsEmpty()) { return; }
	const bool bLate = State.LastPath == SessionPath && State.bLastComplete && !bSessionComplete;
	if (!bHasFootage && !bLate) { return; }
	bHasFootage = false;
	SessionPath = State.LastPath;
	bSessionComplete = State.bLastComplete;
	for (const FString& W : State.LastWarnings) { UE_LOG(LogMangoMotionTracker, Warning, TEXT("Recording: %s"), *W); }
	UE_LOG(LogMangoMotionTracker, Display, TEXT("Recording ready: %s"), *SessionPath);
	OnSessionReady.Broadcast(FString(SessionPath));
}

void UMangoMotionStudioSubsystem::FetchImage(const FString& Key, const FString& Path)
{
	if (!FSlateApplication::IsInitialized() || !Path.StartsWith(TEXT("/api/"))) { return; }
	FPicture& P = Pictures.FindOrAdd(Key);
	if (P.bBusy) { return; }
	P.bBusy = true;
	Request(TEXT("GET"), Path, FString(), [this, Key](bool bOk, const TArray<uint8>& Data)
	{
		FPicture& Pic = Pictures.FindOrAdd(Key);
		Pic.bBusy = false;
		FImage Image;
		if (!bOk || !Data.Num() || !FImageUtils::DecompressImage(Data.GetData(), Data.Num(), Image) || Image.SizeX > 4096 || Image.SizeY > 4096) { return; }
		Image.ChangeFormat(ERawImageFormat::BGRA8, EGammaSpace::sRGB);
		static int32 Serial = 0;
		TSharedPtr<FSlateDynamicImageBrush> Brush = FSlateDynamicImageBrush::CreateWithImageData(FName(*FString::Printf(TEXT("MangoMotionPicture_%d"), ++Serial)),
			FVector2D(Image.SizeX, Image.SizeY), TArray<uint8>(Image.RawData.GetData(), (int32)Image.RawData.Num()));
		if (Brush) { Pic.Before = MoveTemp(Pic.Now); Pic.Now = MoveTemp(Brush); }
	});
}

const FSlateBrush* UMangoMotionStudioSubsystem::FindBrush(const FString& Key) const
{
	const FPicture* P = Pictures.Find(Key);
	return P ? P->Now.Get() : nullptr;
}

void UMangoMotionStudioSubsystem::HandleLine(const FString& Line)
{
	FString NewControl, NewToken, Url, Join;
	if (ParseReady(Line, NewControl, NewToken, Url, Join))
	{
		Control = NewControl; Token = NewToken; OperatorUrl = Url; State.JoinUrl = Join;
		LastAnswer = Now();
		FetchImage(TEXT("qr"), TEXT("/api/qr.png"));
		RefreshUsbCameras();
		UE_LOG(LogMangoMotionTracker, Display, TEXT("Camera server is ready, phones join at %s"), *Join);
		return;
	}
	const TSharedPtr<FJsonObject> Obj = ParseObject(Line);
	FString Event, Text;
	if (Obj && Obj->TryGetStringField(TEXT("event"), Event) && Event == TEXT("error") && Obj->TryGetStringField(TEXT("message"), Text))
	{
		EventError = Error = Text;
		UE_LOG(LogMangoMotionTracker, Warning, TEXT("Studio: %s"), *Text);
	}
}

bool UMangoMotionStudioSubsystem::Tick(float)
{
	int32 Code = 0;
	if (!Process->Pump([this](const FString& Line) { HandleLine(Line); }, Code))
	{
		const bool bAsked = StopRequested > 0.0, bWasRecording = bHasFootage;
		if (!bAsked) { Process->LogTail(); }
		Process.Reset();
		Clear();
		if (!bAsked)
		{
			FString Why = EventError.IsEmpty() ? FString::Printf(TEXT("The camera server stopped unexpectedly (code %d)."), Code) : EventError;
			Why += bWasRecording ? FString::Printf(TEXT(" Footage that already arrived is in %s."), *UMangoMotionTrackerSubsystem::GetTakesDirectory()) : TEXT(" Press Set up cameras to try again.");
			Fail(Why);
		}
		return false;
	}
	const double T = Now();
	if (StopRequested > 0.0)
	{
		if (T - StopRequested > 8.0) { Process->Kill(); }
		return true;
	}
	if (Control.IsEmpty())
	{
		if (T - Started < 60.0) { return true; }
		Process->LogTail();
		Process->Kill();
		Process.Reset();
		Clear();
		Fail(TEXT("The camera server did not start within a minute. See the Output Log (LogMangoMotionTracker)."));
		return false;
	}
	const int32 Left = FMath::CeilToInt(GetCountdown());
	if (Left != LastBeep) { LastBeep = Left; if (GEditor && Left > 0 && Left <= 5) { GEditor->PlayEditorSound(TEXT("/Engine/EditorSounds/Notifications/CompileStart_Cue.CompileStart_Cue")); } }
	if (!bPolling && T - LastPoll > 0.4) { Poll(); }
	if (T - LastThumbs > (State.bRecording ? 2.0 : 1.0))
	{
		LastThumbs = T;
		for (const FMangoMotionCamera& C : State.Cameras) { if (C.bConnected && !C.Thumb.IsEmpty()) { FetchImage(TEXT("thumb/") + C.Id, C.Thumb); } }
	}
	return true;
}

void UMangoMotionStudioSubsystem::Fail(const FString& Message)
{
	Error = Message;
	UE_LOG(LogMangoMotionTracker, Warning, TEXT("Studio: %s"), *Message);
}

void UMangoMotionStudioSubsystem::Clear()
{
	++Generation;
	State = FMangoMotionStudioState();
	Usb.Reset(); Pictures.Reset();
	Control.Reset(); Token.Reset(); OperatorUrl.Reset();
	if (!StopFile.IsEmpty()) { IFileManager::Get().Delete(*StopFile, false, true, true); StopFile.Reset(); }
	StopRequested = StartAnswered = StopAnswered = LastPoll = LastThumbs = LastAnswer = 0.0;
	bPolling = bStartSent = bStopSent = bHasFootage = bSessionComplete = false;
}

void UMangoMotionStudioSubsystem::Deinitialize()
{
	FTSTicker::RemoveTicker(Ticker);
	if (Process)
	{
		// A moment to close files properly, then it goes.
		delete IFileManager::Get().CreateFileWriter(*StopFile);
		int32 Code = 0;
		for (int32 i = 0; i < 20 && Process->Pump([](const FString&) {}, Code); ++i) { FPlatformProcess::Sleep(0.1f); }
		Process.Reset();
		Clear();
	}
	Super::Deinitialize();
}
