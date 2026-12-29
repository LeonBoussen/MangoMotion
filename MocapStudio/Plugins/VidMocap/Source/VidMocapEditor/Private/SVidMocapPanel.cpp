#include "SVidMocapPanel.h"
#include "VidMocapEditorLibrary.h"
#include "VidMocapPerformer.h"
#include "VidMocapProcess.h"
#include "VidMocapSettings.h"
#include "VidMocapStudio.h"
#include "VidMocapTracker.h"
#include "Animation/AnimSequence.h"
#include "DesktopPlatformModule.h"
#include "Editor.h"
#include "Engine/Selection.h"
#include "Engine/SkeletalMesh.h"
#include "EngineUtils.h"
#include "Framework/Application/SlateApplication.h"
#include "HAL/FileManager.h"
#include "HAL/PlatformProcess.h"
#include "LevelSequence.h"
#include "LevelSequenceEditorBlueprintLibrary.h"
#include "Misc/ConfigCacheIni.h"
#include "Misc/PackageName.h"
#include "MovieScene.h"
#include "MovieSceneSequencePlayer.h"
#include "SequencerSettings.h"
#include "Misc/Paths.h"
#include "PropertyCustomizationHelpers.h"
#include "Styling/AppStyle.h"
#include "Subsystems/AssetEditorSubsystem.h"
#include "Widgets/Images/SImage.h"
#include "Widgets/Images/SThrobber.h"
#include "Widgets/Input/SButton.h"
#include "Widgets/Input/SCheckBox.h"
#include "Widgets/Input/SComboBox.h"
#include "Widgets/Input/SEditableTextBox.h"
#include "Widgets/Input/SMultiLineEditableTextBox.h"
#include "Widgets/Input/SSegmentedControl.h"
#include "Widgets/Input/SSpinBox.h"
#include "Widgets/Layout/SBorder.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/Layout/SExpandableArea.h"
#include "Widgets/Layout/SScaleBox.h"
#include "Widgets/Layout/SScrollBox.h"
#include "Widgets/Layout/SWidgetSwitcher.h"
#include "Widgets/Layout/SWrapBox.h"
#include "Widgets/Notifications/SProgressBar.h"
#include "Widgets/SBoxPanel.h"
#include "Widgets/Text/STextBlock.h"

#define LOCTEXT_NAMESPACE "VidMocapPanel"
using EPhase = EVidMocapStudioPhase;

namespace
{
	const FLinearColor Orange(1.f, 0.55f, 0.1f), Green(0.25f, 0.8f, 0.35f), Red(0.9f, 0.12f, 0.1f);

	TSharedRef<SWidget> Row(const FText& Label, TSharedRef<SWidget> Content)
	{
		return SNew(SHorizontalBox)
			+ SHorizontalBox::Slot().AutoWidth().VAlign(VAlign_Center)[SNew(SBox).WidthOverride(150.f)[SNew(STextBlock).Text(Label)]]
			+ SHorizontalBox::Slot().FillWidth(1.f).VAlign(VAlign_Center)[Content];
	}
	TSharedRef<SWidget> Check(const FText& Label, bool& Value)
	{
		return SNew(SCheckBox)
			.IsChecked_Lambda([&Value] { return Value ? ECheckBoxState::Checked : ECheckBoxState::Unchecked; })
			.OnCheckStateChanged_Lambda([&Value](ECheckBoxState S) { Value = S == ECheckBoxState::Checked; })
			[SNew(STextBlock).Text(Label)];
	}
	TSharedRef<STextBlock> Hint(const FText& Text) { return SNew(STextBlock).Text(Text).AutoWrapText(true).ColorAndOpacity(FSlateColor::UseSubduedForeground()); }
	TSharedRef<SWidget> Section(const TAttribute<FText>& Title, TSharedRef<SWidget> Content)
	{
		return SNew(SBorder).Padding(FMargin(12, 8, 12, 10)).BorderImage(FAppStyle::GetBrush("ToolPanel.GroupBorder"))
		[
			SNew(SVerticalBox)
			+ SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 6)[SNew(STextBlock).Text(Title).Font(FCoreStyle::GetDefaultFontStyle("Bold", 12))]
			+ SVerticalBox::Slot().AutoHeight()[Content]
		];
	}
	const FButtonStyle* Primary() { return &FAppStyle::Get().GetWidgetStyle<FButtonStyle>("PrimaryButton"); }
	FText T(const FString& S) { return FText::FromString(S); }
	FString CleanName(const FString& S) { return FPaths::MakeValidFileName(S.TrimStartAndEnd().Replace(TEXT(" "), TEXT("_")), TEXT('_')); }
	auto Idle = [] { UVidMocapTrackerSubsystem* S = GEditor ? GEditor->GetEditorSubsystem<UVidMocapTrackerSubsystem>() : nullptr; return S && !S->IsRunning(); };
}

UVidMocapTrackerSubsystem* SVidMocapPanel::Tracker() { return GEditor ? GEditor->GetEditorSubsystem<UVidMocapTrackerSubsystem>() : nullptr; }
UVidMocapStudioSubsystem* SVidMocapPanel::Studio() { return GEditor ? GEditor->GetEditorSubsystem<UVidMocapStudioSubsystem>() : nullptr; }
const FVidMocapCamera* SVidMocapPanel::Camera(const FString& Id) const { return Studio()->PeekState().Find(Id); }

float SVidMocapPanel::HeightCm() const
{
	const FString H = Height.TrimStartAndEnd().Replace(TEXT(","), TEXT("."));
	if (H.IsEmpty()) { return 0.f; }
	const float V = H.IsNumeric() ? FCString::Atof(*H) : -1.f;
	return V >= 40.f && V <= 300.f ? V : -1.f;
}

void SVidMocapPanel::Construct(const FArguments&)
{
	Body.Mode = TEXT("body");
	Body.Mesh = GetDefault<UVidMocapSettings>()->DefaultBodyMesh.ToSoftObjectPath();
	Face.Mode = TEXT("face");
	Face.Mesh = GetDefault<UVidMocapSettings>()->DefaultFaceMesh.ToSoftObjectPath();
	ExportDir = UVidMocapSettings::ResolvePath(TEXT("Exports"));
	SessionDir = Studio()->GetSessionPath();
	// Continue with the last scene after a restart, so that a face can still be added another day.
	GConfig->GetString(TEXT("VidMocap"), TEXT("Scene"), Name, GEditorPerProjectIni);
	for (FPass* P : { &Body, &Face })
	{
		const FString Asset = FString::Printf(TEXT("AS_%s_%s"), *Name, P == &Body ? TEXT("Body") : TEXT("Face"));
		if (FPackageName::DoesPackageExist(Folder / Asset)) { P->Anim = FSoftObjectPath(Folder / Asset + TEXT(".") + Asset); }
	}
	FaceTicker = FTSTicker::GetCoreTicker().AddTicker(FTickerDelegate::CreateSP(this, &SVidMocapPanel::TickFace), 0.1f);
	Tracker()->OnFinished.AddSP(this, &SVidMocapPanel::OnFinished);
	Studio()->OnSessionReady.AddSP(this, &SVidMocapPanel::OnSessionReady);
	// Adding a face is one task: the rest makes room, so that its picture and buttons stay in view.
	auto WhenNoFace = [this](TSharedRef<SWidget> W) { return SNew(SBox).Visibility_Lambda([this] { return FaceStep == EFaceStep::Closed ? EVisibility::Visible : EVisibility::Collapsed; })[W]; };
	auto SourceIs = [this](int32 S) { return Source == S ? EVisibility::Visible : EVisibility::Collapsed; };

	ChildSlot
	[
		SNew(SVerticalBox)
		+ SVerticalBox::Slot().FillHeight(1.f)
		[
			SAssignNew(Scroll, SScrollBox)
			+ SScrollBox::Slot().Padding(8, 8, 8, 2)
			[
				SNew(SHorizontalBox)
				+ SHorizontalBox::Slot().AutoWidth().VAlign(VAlign_Center).Padding(4, 0, 8, 0)[SNew(STextBlock).Text(LOCTEXT("Name", "Scene name"))]
				+ SHorizontalBox::Slot().FillWidth(1.f)
				[
					SNew(SEditableTextBox).Text_Lambda([this] { return T(Name); }).ToolTipText(LOCTEXT("NameTip", "Used for the recording and for everything made from it"))
					.OnTextCommitted_Lambda([this](const FText& V, ETextCommit::Type) { const FString N = CleanName(V.ToString()); if (!N.IsEmpty()) { Name = N; GConfig->SetString(TEXT("VidMocap"), TEXT("Scene"), *Name, GEditorPerProjectIni); } })
				]
				+ SHorizontalBox::Slot().AutoWidth().VAlign(VAlign_Center).Padding(20, 0, 8, 0)[SNew(STextBlock).Text(LOCTEXT("Height", "Performer height (cm)"))]
				+ SHorizontalBox::Slot().AutoWidth()
				[
					SNew(SBox).WidthOverride(150.f)
					[
						SNew(SEditableTextBox).HintText(LOCTEXT("HeightHint", "e.g. 178")).Text_Lambda([this] { return T(Height); })
						.ToolTipText(LOCTEXT("HeightTip", "Gives the animation the right size. Leave empty to have it estimated."))
						.OnTextCommitted_Lambda([this](const FText& V, ETextCommit::Type) { Height = V.ToString(); Message = HeightCm() < 0.f ? TEXT("The height is in centimetres, between 40 and 300") : TEXT(""); })
					]
				]
			]
			+ SScrollBox::Slot().Padding(8, 4)
			[
				WhenNoFace(Section(LOCTEXT("S1", "1. Record or add video"), SNew(SVerticalBox)
					+ SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Left).Padding(0, 0, 0, 8)
					[
						SNew(SSegmentedControl<int32>).Value_Lambda([this] { return Source; }).OnValueChanged_Lambda([this](int32 V) { Source = V; Message.Reset(); })
						+ SSegmentedControl<int32>::Slot(Cameras).Text(LOCTEXT("SrcCam", "Several cameras")).ToolTip(LOCTEXT("SrcCamTip", "Best quality: phones and USB cameras around one performer"))
						+ SSegmentedControl<int32>::Slot(Files).Text(LOCTEXT("SrcFile", "Video files")).ToolTip(LOCTEXT("SrcFileTip", "You already filmed one performance from several sides"))
						+ SSegmentedControl<int32>::Slot(Single).Text(LOCTEXT("SrcOne", "One video or webcam")).ToolTip(LOCTEXT("SrcOneTip", "Quickest: a single video, or the webcam live"))
					]
					+ SVerticalBox::Slot().AutoHeight()[SNew(SBox).Visibility_Lambda([SourceIs] { return SourceIs(Cameras); })[BuildCameras()]]
					+ SVerticalBox::Slot().AutoHeight()[SNew(SBox).Visibility_Lambda([SourceIs] { return SourceIs(Files); })[BuildFiles()]]
					+ SVerticalBox::Slot().AutoHeight()[SNew(SBox).Visibility_Lambda([SourceIs] { return SourceIs(Single); })[BuildSingle()]]))
			]
			+ SScrollBox::Slot().Padding(8, 4)[SNew(SBox).Visibility_Lambda([this] { return Source == Single || FaceStep != EFaceStep::Closed ? EVisibility::Collapsed : EVisibility::Visible; })[Section(LOCTEXT("S2", "2. Process"), BuildProcess())]]
			+ SScrollBox::Slot().Padding(8, 4)[Section(TAttribute<FText>::CreateLambda([this] { return Source == Single ? LOCTEXT("S3b", "2. Cutscene") : LOCTEXT("S3", "3. Cutscene"); }), BuildCutscene())]
			+ SScrollBox::Slot().Padding(8, 4)[WhenNoFace(Section(TAttribute<FText>::CreateLambda([this] { return Source == Single ? LOCTEXT("S4b", "3. Export to other software") : LOCTEXT("S4", "4. Export to other software"); }), BuildExport()))]
			+ SScrollBox::Slot().Padding(8, 4, 8, 8)[WhenNoFace(BuildSettings())]
		]
		+ SVerticalBox::Slot().AutoHeight().Padding(12, 4)
		[
			SNew(SHorizontalBox)
			+ SHorizontalBox::Slot().FillWidth(1.f).VAlign(VAlign_Center)
			[
				SNew(STextBlock).AutoWrapText(true).Text_Lambda([this] { return T(Tracker()->IsRunning() || Message.IsEmpty() ? Tracker()->GetStatus() : Message); })
			]
			+ SHorizontalBox::Slot().AutoWidth()
			[
				SNew(SButton).Text_Lambda([] { return Tracker()->IsLive() ? LOCTEXT("StopLive", "Stop webcam") : LOCTEXT("Cancel", "Cancel"); })
				.IsEnabled_Lambda([] { return Tracker()->IsRunning(); }).OnClicked_Lambda([this] { bProcessNext = false; Tracker()->Stop(); return FReply::Handled(); })
			]
		]
		+ SVerticalBox::Slot().AutoHeight().Padding(12, 0, 12, 6)[SNew(SProgressBar).Percent_Lambda([]() -> TOptional<float> { return Tracker()->GetProgress(); })]
	];
	RebuildVideos();
	RebuildQuality();
	RegisterActiveTimer(0.2f, FWidgetActiveTimerDelegate::CreateSP(this, &SVidMocapPanel::Refresh));
	if (!Tracker()->IsRunning() && Tracker()->GetDevices().IsEmpty()) { Tracker()->RefreshDevices(); }
}

SVidMocapPanel::~SVidMocapPanel()
{
	FTSTicker::RemoveTicker(FaceTicker);
	if (UVidMocapStudioSubsystem* S = Studio()) { if (bFaceOwnsStudio) { S->StopStudio(); } }
	if (UVidMocapTrackerSubsystem* S = Tracker()) { S->OnFinished.RemoveAll(this); }
	if (UVidMocapStudioSubsystem* S = Studio()) { S->OnSessionReady.RemoveAll(this); }
}

/** Rows are only rebuilt when cameras come or go, so typing a label is never interrupted. */
EActiveTimerReturnType SVidMocapPanel::Refresh(double, float)
{
	FString Key = TEXT("-");
	for (const FVidMocapCamera& C : Studio()->PeekState().Cameras) { Key += C.Id + TEXT("|"); }
	if (Key != CameraKey)
	{
		CameraKey = Key;
		CameraList->ClearChildren();
		for (const FVidMocapCamera& C : Studio()->PeekState().Cameras) { CameraList->AddSlot().AutoHeight().Padding(0, 2)[BuildCameraRow(C.Id)]; }
	}
	const TArray<FVidMocapUsbDevice> Usb = Studio()->GetUsbCameras();
	Key = TEXT("-");
	for (const FVidMocapUsbDevice& D : Usb) { Key += FString::Printf(TEXT("%d%s|"), D.Index, *D.Name); }
	if (Key != UsbKey)
	{
		UsbKey = Key;
		UsbList->ClearChildren();
		for (const FVidMocapUsbDevice& D : Usb)
		{
			const int32 Index = D.Index;
			UsbList->AddSlot().Padding(0, 2, 14, 2)
			[
				SNew(SCheckBox)
				.IsEnabled_Lambda([] { return Studio()->GetPhase() == EPhase::Ready; })
				.IsChecked_Lambda([Index] { for (const FVidMocapUsbDevice& U : Studio()->GetUsbCameras()) { if (U.Index == Index && U.bEnabled) { return ECheckBoxState::Checked; } } return ECheckBoxState::Unchecked; })
				.OnCheckStateChanged_Lambda([Index](ECheckBoxState S) { Studio()->SetUsbCamera(Index, S == ECheckBoxState::Checked); })
				[SNew(STextBlock).Text(T(D.Name.IsEmpty() ? FString::Printf(TEXT("Camera %d"), Index) : D.Name))]
			];
		}
		if (Usb.IsEmpty()) { UsbList->AddSlot()[Hint(LOCTEXT("NoUsb", "none found"))]; }
	}
	Key = TEXT("-");
	for (const FVidMocapCamera& C : Studio()->PeekState().Cameras) { Key += C.Id + C.Label + TEXT("|"); }
	if (Key != FaceKey)
	{
		// Only a choice when there is more than one camera.
		FaceKey = Key;
		FaceCameraList->ClearChildren();
		const TArray<FVidMocapCamera> Cameras = Studio()->PeekState().Cameras;
		for (const FVidMocapCamera& C : Cameras)
		{
			if (Cameras.Num() < 2) { break; }
			FaceCameraList->AddSlot().Padding(0, 2, 14, 2)
			[
				SNew(SCheckBox).Style(FAppStyle::Get(), "RadioButton").IsEnabled_Lambda([this] { return FaceStep == EFaceStep::Camera; })
				.IsChecked_Lambda([this, Id = C.Id] { return FaceCamera == Id ? ECheckBoxState::Checked : ECheckBoxState::Unchecked; })
				.OnCheckStateChanged_Lambda([this, Id = C.Id](ECheckBoxState) { FaceCamera = Id; })
				[SNew(STextBlock).Text(T(C.Label))]
			];
		}
	}
	return EActiveTimerReturnType::Continue;
}

TSharedRef<SWidget> SVidMocapPanel::BuildCameras()
{
	auto IsOn = [] { const EPhase P = Studio()->GetPhase(); return P != EPhase::Off && P != EPhase::Starting; };
	return SNew(SVerticalBox)
		// Off
		+ SVerticalBox::Slot().AutoHeight()
		[
			SNew(SVerticalBox).Visibility_Lambda([IsOn] { return IsOn() ? EVisibility::Collapsed : EVisibility::Visible; })
			+ SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 8)[Hint(LOCTEXT("CamHint", "Put 2 to 6 phones or USB cameras around one performer. Phones need no app: they scan a code and must be on the same Wi-Fi as this PC."))]
			+ SVerticalBox::Slot().AutoHeight()
			[
				SNew(SHorizontalBox)
				+ SHorizontalBox::Slot().AutoWidth()
				[
					SNew(SButton).ButtonStyle(Primary()).ContentPadding(FMargin(16, 5)).Text(LOCTEXT("Setup", "Set up cameras"))
					.IsEnabled_Lambda([] { return Studio()->GetPhase() == EPhase::Off; }).OnClicked_Lambda([this] { Message.Reset(); Studio()->StartStudio(); return FReply::Handled(); })
				]
				+ SHorizontalBox::Slot().AutoWidth().VAlign(VAlign_Center).Padding(10, 0)[SNew(SThrobber).Visibility_Lambda([] { return Studio()->GetPhase() == EPhase::Starting ? EVisibility::Visible : EVisibility::Collapsed; })]
				+ SHorizontalBox::Slot().FillWidth(1.f).VAlign(VAlign_Center).Padding(10, 0)
				[
					SNew(STextBlock).AutoWrapText(true).Text_Lambda([] { return T(Studio()->GetStatus()); })
					.ColorAndOpacity_Lambda([] { return Studio()->GetError().IsEmpty() ? FSlateColor::UseSubduedForeground() : FSlateColor(Orange); })
				]
			]
		]
		// On
		+ SVerticalBox::Slot().AutoHeight()
		[
			SNew(SVerticalBox).Visibility_Lambda([IsOn] { return IsOn() ? EVisibility::Visible : EVisibility::Collapsed; })
			+ SVerticalBox::Slot().AutoHeight()
			[
				SNew(SHorizontalBox)
				+ SHorizontalBox::Slot().AutoWidth().Padding(0, 0, 14, 0)
				[
					SNew(SBox).WidthOverride(190.f)
					[
						SNew(SVerticalBox)
						+ SVerticalBox::Slot().AutoHeight()[SNew(STextBlock).Text(LOCTEXT("Scan", "Scan with each phone")).Font(FCoreStyle::GetDefaultFontStyle("Bold", 10))]
						+ SVerticalBox::Slot().AutoHeight().Padding(0, 4)
						[
							SNew(SBox).WidthOverride(190.f).HeightOverride(190.f)
							[
								SNew(SScaleBox).Stretch(EStretch::ScaleToFit)
								[SNew(SImage).Image_Lambda([]() -> const FSlateBrush* { const FSlateBrush* B = Studio()->GetQrBrush(); return B ? B : FAppStyle::GetBrush("WhiteBrush"); })]
							]
						]
						+ SVerticalBox::Slot().AutoHeight()
						[
							SNew(SMultiLineEditableTextBox).IsReadOnly(true).AutoWrapText(true).WrappingPolicy(ETextWrappingPolicy::AllowPerCharacterWrapping).Text_Lambda([] { return T(Studio()->PeekState().JoinUrl); })
							.ToolTipText(LOCTEXT("JoinTip", "The address behind the code, to type or send. The phone warns once that the page is not verified: that is this PC, continue."))
						]
						+ SVerticalBox::Slot().AutoHeight().Padding(0, 4)
						[
							SNew(SButton).HAlign(HAlign_Center).Text(LOCTEXT("Browser", "Open in browser")).ToolTipText(LOCTEXT("BrowserTip", "A bigger code and the same controls, handy on a second screen")).OnClicked_Lambda([] { Studio()->OpenOperatorPage(); return FReply::Handled(); })
						]
					]
				]
				+ SHorizontalBox::Slot().FillWidth(1.f)
				[
					SNew(SVerticalBox)
					+ SVerticalBox::Slot().AutoHeight()
					[
						SNew(SHorizontalBox)
						+ SHorizontalBox::Slot().FillWidth(1.f).VAlign(VAlign_Center)
						[
							SNew(STextBlock).Font(FCoreStyle::GetDefaultFontStyle("Bold", 10))
							.Text_Lambda([] { int32 N = 0; for (const FVidMocapCamera& C : Studio()->PeekState().Cameras) { N += C.bConnected; } return FText::Format(LOCTEXT("Count", "Cameras connected: {0}"), N); })
						]
						+ SHorizontalBox::Slot().AutoWidth()
						[
							SNew(SButton).Text(LOCTEXT("Off", "Turn cameras off")).IsEnabled_Lambda([] { const EPhase P = Studio()->GetPhase(); return P == EPhase::Ready || P == EPhase::Uploading; }).OnClicked_Lambda([] { Studio()->StopStudio(); return FReply::Handled(); })
						]
					]
					+ SVerticalBox::Slot().AutoHeight()[SAssignNew(CameraList, SVerticalBox)]
					+ SVerticalBox::Slot().AutoHeight().Padding(0, 6)
					[
						SNew(SHorizontalBox)
						+ SHorizontalBox::Slot().AutoWidth().VAlign(VAlign_Center).Padding(0, 0, 10, 0)[SNew(STextBlock).Text(LOCTEXT("Usb", "USB cameras"))]
						+ SHorizontalBox::Slot().FillWidth(1.f).VAlign(VAlign_Center)[SAssignNew(UsbList, SWrapBox).UseAllottedSize(true)]
						+ SHorizontalBox::Slot().AutoWidth()[SNew(SButton).Text(LOCTEXT("UsbFind", "Search again")).OnClicked_Lambda([] { Studio()->RefreshUsbCameras(); return FReply::Handled(); })]
					]
					+ SVerticalBox::Slot().AutoHeight()
					[
						Hint(LOCTEXT("CamTips", "Keep the cameras still, with the whole body in view. Start each recording by walking around a little: that is how the cameras find out where they stand. A phone that films only the face gets the role Face."))
					]
				]
			]
			+ SVerticalBox::Slot().AutoHeight().Padding(0, 8, 0, 0)[BuildRecordBar()]
		];
}

TSharedRef<SWidget> SVidMocapPanel::BuildCameraRow(const FString& Id)
{
	return SNew(SBorder).Padding(5).BorderImage(FAppStyle::GetBrush("Brushes.Recessed"))
	[
		SNew(SHorizontalBox)
		+ SHorizontalBox::Slot().AutoWidth()
		[
			SNew(SBox).WidthOverride(96.f).HeightOverride(54.f)
			[
				SNew(SScaleBox).Stretch(EStretch::ScaleToFit)
				[SNew(SImage).Image_Lambda([Id]() -> const FSlateBrush* { const FSlateBrush* B = Studio()->GetThumbBrush(Id); return B ? B : FAppStyle::GetBrush("NoBrush"); })]
			]
		]
		+ SHorizontalBox::Slot().FillWidth(1.f).VAlign(VAlign_Center).Padding(8, 0)
		[
			SNew(SVerticalBox)
			+ SVerticalBox::Slot().AutoHeight()
			[
				SNew(SHorizontalBox)
				+ SHorizontalBox::Slot().FillWidth(1.f)
				[
					SNew(SEditableTextBox).ToolTipText(LOCTEXT("LabelTip", "Name of this camera")).Text_Lambda([this, Id] { const FVidMocapCamera* C = Camera(Id); return C ? T(C->Label) : FText(); })
					.OnTextCommitted_Lambda([this, Id](const FText& V, ETextCommit::Type) { const FVidMocapCamera* C = Camera(Id); if (C && C->Label != V.ToString()) { Studio()->SetCamera(Id, V.ToString(), FString(C->Role)); } })
				]
				+ SHorizontalBox::Slot().AutoWidth().Padding(8, 0)
				[
					SNew(SSegmentedControl<int32>).IsEnabled_Lambda([] { return Studio()->GetPhase() == EPhase::Ready; })
					.Value_Lambda([this, Id] { const FVidMocapCamera* C = Camera(Id); return C && C->Role == TEXT("face") ? 1 : 0; })
					.OnValueChanged_Lambda([this, Id](int32 V) { if (const FVidMocapCamera* C = Camera(Id)) { Studio()->SetCamera(Id, FString(C->Label), V ? TEXT("face") : TEXT("body")); } })
					+ SSegmentedControl<int32>::Slot(0).Text(LOCTEXT("RoleBody", "Body")).ToolTip(LOCTEXT("RoleBodyTip", "Films the whole person"))
					+ SSegmentedControl<int32>::Slot(1).Text(LOCTEXT("RoleFace", "Face")).ToolTip(LOCTEXT("RoleFaceTip", "Close-up of the face only"))
				]
				+ SHorizontalBox::Slot().AutoWidth()
				[
					SNew(SButton).Text(LOCTEXT("Remove", "Remove")).IsEnabled_Lambda([] { return Studio()->GetPhase() == EPhase::Ready; }).OnClicked_Lambda([Id] { Studio()->RemoveCamera(Id); return FReply::Handled(); })
				]
			]
			+ SVerticalBox::Slot().AutoHeight().Padding(2, 4, 0, 0)
			[
				SNew(STextBlock).AutoWrapText(true)
				.Text_Lambda([this, Id]
				{
					const FVidMocapCamera* C = Camera(Id);
					if (!C) { return FText(); }
					const FString Warning = C->Warning();
					if (!Warning.IsEmpty() && !(C->Error.IsEmpty() && C->bConnected && C->bReady)) { return T(Warning); }
					TArray<FString> Facts;
					Facts.Add(C->bRecording ? TEXT("Recording") : TEXT("Ready"));
					if (C->Width > 0) { Facts.Add(FString::Printf(TEXT("%dx%d, %.0f fps"), C->Width, C->Height, C->Fps)); }
					Facts.Add(C->SyncMs < 0.f ? FString(TEXT("syncing clock")) : FString::Printf(TEXT("in sync within %.0f ms"), FMath::Max(1.f, C->SyncMs)));
					if (C->Battery >= 0.f) { Facts.Add(FString::Printf(TEXT("battery %.0f%%"), C->Battery * 100.f)); }
					if (C->Upload < 1.f) { Facts.Add(FString::Printf(TEXT("footage received %d%%"), FMath::FloorToInt(C->Upload * 100.f))); }
					if (!Warning.IsEmpty()) { Facts.Add(Warning); }
					return T(FString::Join(Facts, TEXT("   |   ")));
				})
				.ColorAndOpacity_Lambda([this, Id]
				{
					const FVidMocapCamera* C = Camera(Id);
					return C && !C->Warning().IsEmpty() ? FSlateColor(Orange) : FSlateColor::UseSubduedForeground();
				})
			]
		]
	];
}

TSharedRef<SWidget> SVidMocapPanel::BuildRecordBar()
{
	auto Busy = [] { const EPhase P = Studio()->GetPhase(); return P == EPhase::Recording || P == EPhase::Countdown; };
	return SNew(SHorizontalBox)
		+ SHorizontalBox::Slot().AutoWidth()
		[
			SNew(SButton).ButtonStyle(Primary()).ContentPadding(FMargin(20, 5)).Text(LOCTEXT("Rec", "Record")).IsEnabled_Lambda([] { return Studio()->GetPhase() == EPhase::Ready; })
			.OnClicked_Lambda([this] { Message.Reset(); Studio()->StartRecording(Name, HeightCm(), (float)Countdown); return FReply::Handled(); })
		]
		+ SHorizontalBox::Slot().AutoWidth().Padding(6, 0)
		[
			SNew(SButton).ContentPadding(FMargin(20, 5)).Text(LOCTEXT("RecStop", "Stop")).IsEnabled_Lambda(Busy).OnClicked_Lambda([] { Studio()->StopRecording(); return FReply::Handled(); })
		]
		+ SHorizontalBox::Slot().AutoWidth().VAlign(VAlign_Center).Padding(8, 0, 6, 0)[SNew(STextBlock).Text(LOCTEXT("Countdown", "Countdown (s)"))]
		+ SHorizontalBox::Slot().AutoWidth().VAlign(VAlign_Center)
		[
			SNew(SBox).WidthOverride(60.f)[SNew(SSpinBox<int32>).MinValue(0).MaxValue(60).MaxSliderValue(20).Value_Lambda([this] { return Countdown; }).OnValueChanged_Lambda([this](int32 V) { Countdown = V; })]
		]
		+ SHorizontalBox::Slot().AutoWidth().VAlign(VAlign_Center).Padding(16, 0, 10, 0)
		[
			SNew(STextBlock).Font(FCoreStyle::GetDefaultFontStyle("Bold", 16))
			.Text_Lambda([]
			{
				if (Studio()->GetPhase() == EPhase::Countdown) { return T(FString::FromInt(FMath::CeilToInt(Studio()->GetCountdown()))); }
				const int32 S = FMath::FloorToInt(Studio()->GetElapsed());
				return T(FString::Printf(TEXT("%02d:%02d"), S / 60, S % 60));
			})
			.ColorAndOpacity_Lambda([Busy] { return Busy() ? FSlateColor(Red) : FSlateColor::UseSubduedForeground(); })
		]
		+ SHorizontalBox::Slot().FillWidth(1.f).VAlign(VAlign_Center)
		[
			SNew(STextBlock).AutoWrapText(true).Text_Lambda([] { return T(Studio()->GetStatus()); })
			.ColorAndOpacity_Lambda([] { return Studio()->GetError().IsEmpty() && Studio()->PeekState().Notices.IsEmpty() ? FSlateColor::UseForeground() : FSlateColor(Orange); })
		];
}

TArray<FString> SVidMocapPanel::PickVideos(bool bMany, const FString& Start)
{
	IDesktopPlatform* Desktop = FDesktopPlatformModule::Get();
	TArray<FString> Picked;
	if (Desktop)
	{
		Desktop->OpenFileDialog(FSlateApplication::Get().FindBestParentWindowHandleForDialogs(AsShared()), bMany ? TEXT("Choose videos of the same performance") : TEXT("Choose video"), Start, TEXT(""),
			TEXT("Video|*.mp4;*.mov;*.avi;*.mkv;*.webm;*.m4v;*.ogv"), bMany ? EFileDialogFlags::Multiple : EFileDialogFlags::None, Picked);
	}
	for (FString& P : Picked) { P = FPaths::ConvertRelativePathToFull(P); }
	return Picked;
}

void SVidMocapPanel::AddVideos(const TArray<FString>& Paths)
{
	for (const FString& P : Paths)
	{
		const FString Path = P.TrimStartAndEnd().TrimQuotes();
		if (Path.IsEmpty() || Videos.ContainsByPredicate([&Path](const FVideo& V) { return V.Path == Path; })) { continue; }
		if (!FPaths::FileExists(Path)) { Message = FString::Printf(TEXT("Video not found: %s"), *Path); continue; }
		Videos.Add({ Path });
	}
	RebuildVideos();
}

TSharedRef<SWidget> SVidMocapPanel::BuildFiles()
{
	return SNew(SVerticalBox)
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 6)
		[
			Hint(LOCTEXT("FilesHint", "Add videos of the same performance, filmed at the same time from different sides. They may start at different moments. One of them may be a close-up of the face."))
		]
		+ SVerticalBox::Slot().AutoHeight()
		[
			SNew(SHorizontalBox)
			+ SHorizontalBox::Slot().AutoWidth()
			[
				SNew(SButton).ButtonStyle(Primary()).Text(LOCTEXT("AddFiles", "Add video files")).OnClicked_Lambda([this] { Message.Reset(); AddVideos(PickVideos(true, Videos.Num() ? FPaths::GetPath(Videos.Last().Path) : FString())); return FReply::Handled(); })
			]
			+ SHorizontalBox::Slot().FillWidth(1.f).VAlign(VAlign_Center).Padding(8, 0, 0, 0)
			[
				SAssignNew(PasteBox, SEditableTextBox).HintText(LOCTEXT("PasteHint", "or paste the path of a video here and press Enter"))
				.OnTextCommitted_Lambda([this](const FText& V, ETextCommit::Type Type) { if (Type == ETextCommit::OnEnter) { Message.Reset(); AddVideos({ V.ToString() }); PasteBox->SetText(FText::GetEmpty()); } })
			]
		]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 6, 0, 0)[SAssignNew(VideoList, SVerticalBox)];
}

void SVidMocapPanel::RebuildVideos()
{
	VideoList->ClearChildren();
	for (const FVideo& V : Videos)
	{
		const FString Path = V.Path;
		auto Find = [this, Path] { return Videos.FindByPredicate([&Path](const FVideo& X) { return X.Path == Path; }); };
		VideoList->AddSlot().AutoHeight().Padding(0, 2)
		[
			SNew(SHorizontalBox)
			+ SHorizontalBox::Slot().FillWidth(1.f).VAlign(VAlign_Center)[SNew(STextBlock).Text(T(FPaths::GetCleanFilename(Path))).ToolTipText(T(Path))]
			+ SHorizontalBox::Slot().AutoWidth().Padding(8, 0)
			[
				SNew(SSegmentedControl<int32>).Value_Lambda([Find] { const FVideo* X = Find(); return X && X->bFace ? 1 : 0; })
				// There is one face, so one close-up.
				.OnValueChanged_Lambda([this, Find](int32 N) { if (N) { for (FVideo& X : Videos) { X.bFace = false; } } if (FVideo* X = Find()) { X->bFace = N == 1; } })
				+ SSegmentedControl<int32>::Slot(0).Text(LOCTEXT("RoleBody", "Body"))
				+ SSegmentedControl<int32>::Slot(1).Text(LOCTEXT("RoleFace", "Face"))
			]
			+ SHorizontalBox::Slot().AutoWidth()
			[
				SNew(SButton).Text(LOCTEXT("Remove", "Remove")).OnClicked_Lambda([this, Path]
				{
					Videos.RemoveAll([&Path](const FVideo& X) { return X.Path == Path; });
					// Not now: this button is in the list that gets rebuilt.
					RegisterActiveTimer(0.f, FWidgetActiveTimerDelegate::CreateLambda([this](double, float) { RebuildVideos(); return EActiveTimerReturnType::Stop; }));
					return FReply::Handled();
				})
			]
		];
	}
}

TSharedRef<SWidget> SVidMocapPanel::BuildSingle()
{
	return SNew(SVerticalBox)
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 4)
		[
			Row(LOCTEXT("Camera", "Webcam"), SNew(SHorizontalBox)
				+ SHorizontalBox::Slot().FillWidth(1.f)
				[
					SAssignNew(WebcamBox, SComboBox<TSharedPtr<FString>>).OptionsSource(&Webcams)
					.OnGenerateWidget_Lambda([](TSharedPtr<FString> S) { return SNew(STextBlock).Text(T(*S)); })
					.OnSelectionChanged_Lambda([this](TSharedPtr<FString> S, ESelectInfo::Type) { Webcam = S; })
					[SNew(STextBlock).Text_Lambda([this] { return Webcam ? T(*Webcam) : LOCTEXT("NoCam", "Default camera (0)"); })]
				]
				+ SHorizontalBox::Slot().AutoWidth()[SNew(SButton).Text(LOCTEXT("Find", "Find cameras")).IsEnabled_Lambda(Idle).OnClicked_Lambda([] { Tracker()->RefreshDevices(); return FReply::Handled(); })])
		]
		+ SVerticalBox::Slot().AutoHeight()[BuildPass(Body, LOCTEXT("BodyTitle", "Body"), LOCTEXT("BodyHint", "Whole person in frame, steady camera."))]
		+ SVerticalBox::Slot().AutoHeight()[BuildPass(Face, LOCTEXT("FaceTitle", "Face (optional, any time later)"), LOCTEXT("FaceHint", "Close-up, even light, look roughly at the lens."))];
}

TSharedRef<SWidget> SVidMocapPanel::AssetPicker(UClass* Class, FSoftObjectPath& Path)
{
	return SNew(SObjectPropertyEntryBox).AllowedClass(Class).DisplayThumbnail(false)
		.ObjectPath_Lambda([&Path] { return Path.ToString(); })
		.OnObjectChanged_Lambda([&Path](const FAssetData& A) { Path = A.GetSoftObjectPath(); });
}

TSharedRef<SWidget> SVidMocapPanel::BuildPass(FPass& Pass, const FText& Title, const FText& HintText)
{
	FPass* P = &Pass;
	return SNew(SVerticalBox)
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 6, 0, 0)[SNew(STextBlock).Text(Title).Font(FCoreStyle::GetDefaultFontStyle("Bold", 10))]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 4)[Hint(HintText)]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 2)
		[
			Row(LOCTEXT("Video", "Video file"), SNew(SHorizontalBox)
				+ SHorizontalBox::Slot().FillWidth(1.f)[SNew(SEditableTextBox).Text_Lambda([P] { return T(P->Video); }).OnTextCommitted_Lambda([P](const FText& V, ETextCommit::Type) { P->Video = V.ToString().TrimStartAndEnd().TrimQuotes(); })]
				+ SHorizontalBox::Slot().AutoWidth()[SNew(SButton).Text(LOCTEXT("Browse", "Browse")).OnClicked_Lambda([this, P] { const TArray<FString> F = PickVideos(false, FPaths::GetPath(P->Video)); if (F.Num()) { P->Video = F[0]; } return FReply::Handled(); })]
				+ SHorizontalBox::Slot().AutoWidth()[SNew(SButton).ButtonStyle(Primary()).Text(LOCTEXT("Track", "Track video")).IsEnabled_Lambda(Idle).OnClicked_Lambda([this, P] { Message.Reset(); bFaceFromSession = false; bOwnJob = Tracker()->TrackVideo(P->Mode, P->Video, Name); return FReply::Handled(); })])
		]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 2)
		[
			Row(LOCTEXT("Live", "Or live"), SNew(SHorizontalBox)
				+ SHorizontalBox::Slot().AutoWidth()[SNew(SButton).Text(LOCTEXT("GoLive", "Start webcam")).IsEnabled_Lambda(Idle)
					.OnClicked_Lambda([this, P]
					{
						Message.Reset(); bFaceFromSession = false;
						FString Index = TEXT("0"), Rest;
						if (Webcam) { Webcam->Split(TEXT(":"), &Index, &Rest); }
						GetMutableDefault<UVidMocapSettings>()->LiveBodyMesh = TSoftObjectPtr<USkeletalMesh>(Body.Mesh);
						if (!UVidMocapEditorLibrary::EnsureLiveLinkSource()) { Message = TEXT("Could not create the Live Link source"); }
						bOwnJob = Tracker()->StartLive(P->Mode, Index, P->bRecord, Name);
						return FReply::Handled();
					})]
				+ SHorizontalBox::Slot().AutoWidth().VAlign(VAlign_Center).Padding(8, 0)[Check(LOCTEXT("Record", "Record, make an animation on stop"), P->bRecord)])
		];
}

TSharedRef<SWidget> SVidMocapPanel::BuildProcess()
{
	return SNew(SVerticalBox)
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 6)
		[
			SNew(SBox).Visibility_Lambda([this] { return Source == Cameras ? EVisibility::Visible : EVisibility::Collapsed; })
			[
				Row(LOCTEXT("Recording", "Recording"), SNew(SHorizontalBox)
					+ SHorizontalBox::Slot().FillWidth(1.f)
					[
						SNew(SEditableTextBox).HintText(LOCTEXT("RecHint", "Filled in after recording")).Text_Lambda([this] { return T(SessionDir); }).OnTextCommitted_Lambda([this](const FText& V, ETextCommit::Type) { SessionDir = V.ToString().TrimStartAndEnd().TrimQuotes(); })
					]
					+ SHorizontalBox::Slot().AutoWidth()
					[
						SNew(SButton).Text(LOCTEXT("OpenRec", "Open earlier recording")).OnClicked_Lambda([this]
						{
							FString Dir;
							if (IDesktopPlatform* Desktop = FDesktopPlatformModule::Get())
							{
								if (Desktop->OpenDirectoryDialog(FSlateApplication::Get().FindBestParentWindowHandleForDialogs(AsShared()), TEXT("Choose the folder of a recording"), UVidMocapTrackerSubsystem::GetTakesDirectory(), Dir)) { SessionDir = FPaths::ConvertRelativePathToFull(Dir); Message.Reset(); }
							}
							return FReply::Handled();
						})
					])
			]
		]
		+ SVerticalBox::Slot().AutoHeight()
		[
			SNew(SHorizontalBox)
			+ SHorizontalBox::Slot().AutoWidth()
			[
				SNew(SButton).ButtonStyle(Primary()).ContentPadding(FMargin(20, 5)).Text(LOCTEXT("Process", "Process"))
				.IsEnabled_Lambda([this] { return !Tracker()->IsRunning() && (Source == Files ? Videos.Num() > 0 : !SessionDir.IsEmpty()); }).OnClicked_Lambda([this] { Process(); return FReply::Handled(); })
			]
			+ SHorizontalBox::Slot().FillWidth(1.f).VAlign(VAlign_Center).Padding(10, 0)[Hint(LOCTEXT("ProcHint", "Combines the cameras into one body animation, and a face animation when there is a face camera. Takes a few minutes; you can keep working."))]
		]
		+ SVerticalBox::Slot().AutoHeight()[SAssignNew(QualityBox, SVerticalBox)];
}

void SVidMocapPanel::RebuildQuality()
{
	QualityBox->ClearChildren();
	const FVidMocapQuality Q = Tracker()->GetQuality();
	if (Q.Score < 0.f && Q.Cameras.IsEmpty() && Q.Advice.IsEmpty()) { return; }
	const FLinearColor Color = Q.Score >= 65.f ? Green : Orange;
	if (Q.Score >= 0.f)
	{
		QualityBox->AddSlot().AutoHeight().Padding(0, 10, 0, 2)
		[
			SNew(SHorizontalBox)
			+ SHorizontalBox::Slot().AutoWidth().VAlign(VAlign_Center)[SNew(STextBlock).Font(FCoreStyle::GetDefaultFontStyle("Bold", 13)).ColorAndOpacity(Color).Text(T(FString::Printf(TEXT("Quality %.0f / 100: %s"), Q.Score, *Q.Word())))]
			+ SHorizontalBox::Slot().FillWidth(1.f).VAlign(VAlign_Center).Padding(14, 0)[SNew(SProgressBar).Percent(Q.Score / 100.f).FillColorAndOpacity(Color)]
		];
	}
	const TMap<FString, FString> Labels = UVidMocapTrackerSubsystem::GetSessionLabels(Tracker()->GetSessionPath());
	for (const FVidMocapCameraQuality& C : Q.Cameras)
	{
		FString Line = Labels.FindRef(C.Id);
		if (Line.IsEmpty()) { Line = C.Id; }
		Line += C.bUsed ? TEXT(": used") : TEXT(": not used");
		if (C.bUsed && C.Coverage >= 0.f) { Line += FString::Printf(TEXT(", performer in view %.0f%% of the time"), C.Coverage * 100.f); }
		if (C.bUsed && C.ReprojPx >= 0.f) { Line += FString::Printf(TEXT(", off by %.1f pixels"), C.ReprojPx); }
		if (!C.Note.IsEmpty()) { Line += TEXT(". ") + C.Note; }
		QualityBox->AddSlot().AutoHeight().Padding(0, 1)[SNew(STextBlock).AutoWrapText(true).Text(T(Line)).ColorAndOpacity(C.bUsed ? FSlateColor::UseSubduedForeground() : FSlateColor(Orange))];
	}
	for (const FString& A : Q.Advice) { QualityBox->AddSlot().AutoHeight().Padding(0, 3, 0, 0)[SNew(STextBlock).AutoWrapText(true).Text(T(TEXT("Tip: ") + A))]; }
}

TSharedRef<SWidget> SVidMocapPanel::BuildCutscene()
{
	return SNew(SVerticalBox)
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 2)[Row(LOCTEXT("BodyAnim", "Body animation"), AssetPicker(UAnimSequence::StaticClass(), Body.Anim))]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 2)[Row(LOCTEXT("FaceAnim", "Face animation"), AssetPicker(UAnimSequence::StaticClass(), Face.Anim))]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 2)
		[
			Row(LOCTEXT("Character", "Character"), SNew(SHorizontalBox)
				+ SHorizontalBox::Slot().FillWidth(1.f).VAlign(VAlign_Center)
				[
					SNew(STextBlock).Text_Lambda([this] { const AActor* A = FindCharacter(); return A ? T(A->GetActorLabel()) : LOCTEXT("NoChar", "Select one in the level, or add one"); })
				]
				+ SHorizontalBox::Slot().AutoWidth()[SNew(SButton).Text(LOCTEXT("AddChar", "Add character to level")).OnClicked_Lambda([this] { AddCharacter(); return FReply::Handled(); })])
		]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 2)
		[
			Row(LOCTEXT("Offset", "Face offset (s)"), SNew(SBox).HAlign(HAlign_Left)[SNew(SBox).WidthOverride(110.f)
				[SNew(SSpinBox<float>).ToolTipText(LOCTEXT("OffsetTip", "Moves the face later or earlier when it was filmed separately. Cameras of one recording are already in sync."))
				.MinSliderValue(-5.f).MaxSliderValue(5.f).Value_Lambda([this] { return FaceOffset; }).OnValueChanged_Lambda([this](float V) { FaceOffset = V; })
				// Right after adding a face, a new offset moves it at once.
				.OnValueCommitted_Lambda([this](float V, ETextCommit::Type) { FaceOffset = V; if (bFaceApplied && (FaceStep == EFaceStep::Choose || FaceStep == EFaceStep::Camera)) { ApplyFace(Cast<UAnimSequence>(Face.Anim.TryLoad())); } })]])
		]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 6, 0, 0)
		[
			SNew(SHorizontalBox)
			+ SHorizontalBox::Slot().AutoWidth()
			[
				SNew(SButton).ButtonStyle(Primary()).Text(LOCTEXT("Build", "Build cutscene")).ToolTipText(LOCTEXT("BuildTip", "Puts the body animation on the character. A face recorded together with it is added too."))
				.OnClicked_Lambda([this] { BuildCutsceneNow(); return FReply::Handled(); })
			]
			+ SHorizontalBox::Slot().AutoWidth().Padding(6, 0)
			[
				SNew(SButton).Text(LOCTEXT("AddFace", "Add / replace face layer")).ToolTipText(LOCTEXT("AddFaceTip", "Record the face now with a phone or webcam, or use a video. Changes only the face, the body stays as it is")).OnClicked_Lambda([this] { OpenFace(); return FReply::Handled(); })
			]
		]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 6, 0, 0)
		[
			SNew(STextBlock).AutoWrapText(true).ColorAndOpacity(Orange).Text_Lambda([this] { return T(CutsceneNote); }).Visibility_Lambda([this] { return CutsceneNote.IsEmpty() ? EVisibility::Collapsed : EVisibility::Visible; })
		]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 6, 0, 0)[BuildFace()];
}

TSharedRef<SWidget> SVidMocapPanel::BuildExport()
{
	return SNew(SVerticalBox)
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 4)[Hint(LOCTEXT("ExpHint", "FBX opens in Blender, Maya and Unity. BVH is the plain skeleton motion for other tools, with the face as a table (.csv) next to it."))]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 2)
		[
			Row(LOCTEXT("ExpDir", "Export folder"), SNew(SHorizontalBox)
				+ SHorizontalBox::Slot().FillWidth(1.f)[SNew(SEditableTextBox).Text_Lambda([this] { return T(ExportDir); }).OnTextCommitted_Lambda([this](const FText& V, ETextCommit::Type) { const FString D = V.ToString().TrimStartAndEnd().TrimQuotes(); if (!D.IsEmpty()) { ExportDir = UVidMocapSettings::ResolvePath(D); } })]
				+ SHorizontalBox::Slot().AutoWidth()[SNew(SButton).Text(LOCTEXT("OpenDir", "Open folder")).OnClicked_Lambda([this] { IFileManager::Get().MakeDirectory(*ExportDir, true); FPlatformProcess::ExploreFolder(*ExportDir); return FReply::Handled(); })])
		]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 6, 0, 0)
		[
			SNew(SHorizontalBox)
			+ SHorizontalBox::Slot().AutoWidth()[SNew(SButton).Text(LOCTEXT("ExpFbx", "Export body FBX")).IsEnabled_Lambda([this] { return !Body.Anim.IsNull(); }).OnClicked_Lambda([this] { ExportFbx(Body); return FReply::Handled(); })]
			+ SHorizontalBox::Slot().AutoWidth().Padding(6, 0)[SNew(SButton).Text(LOCTEXT("ExpFace", "Export face FBX")).ToolTipText(LOCTEXT("ExpFaceTip", "The 52 ARKit weights as animated properties on the root bone. Blender ignores those, use the .csv from Export BVH there.")).IsEnabled_Lambda([this] { return !Face.Anim.IsNull(); }).OnClicked_Lambda([this] { ExportFbx(Face); return FReply::Handled(); })]
			+ SHorizontalBox::Slot().AutoWidth()[SNew(SButton).Text(LOCTEXT("ExpBvh", "Export BVH")).IsEnabled_Lambda([this] { return !Tracker()->IsRunning() && !(Body.Anim.IsNull() && Face.Anim.IsNull()); }).OnClicked_Lambda([this] { ExportBvh(); return FReply::Handled(); })]
			+ SHorizontalBox::Slot().AutoWidth().VAlign(VAlign_Center).Padding(14, 0)[Check(LOCTEXT("ExpMesh", "Include the character in the body FBX"), bExportMesh)]
		];
}

TSharedRef<SWidget> SVidMocapPanel::BuildSettings()
{
	return SNew(SExpandableArea).InitiallyCollapsed(true).AreaTitle(LOCTEXT("Settings", "Settings")).Padding(8).BodyContent()
	[
		SNew(SVerticalBox)
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 2)[Row(LOCTEXT("Folder", "Content folder"), SNew(SEditableTextBox).Text_Lambda([this] { return T(Folder); }).OnTextCommitted_Lambda([this](const FText& V, ETextCommit::Type) { Folder = V.ToString().TrimStartAndEnd(); }))]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 2)[Row(LOCTEXT("BodyMesh", "Body target mesh"), AssetPicker(USkeletalMesh::StaticClass(), Body.Mesh))]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 2)[Row(LOCTEXT("FaceMesh", "Face target mesh"), AssetPicker(USkeletalMesh::StaticClass(), Face.Mesh))]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 2)[Check(LOCTEXT("Root", "Horizontal travel on root bone"), bRootMotion)]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 2)[Check(LOCTEXT("Head", "Include head rotation in the face (off when layering over a body)"), bHeadRotation)]
	];
}

void SVidMocapPanel::Process()
{
	Message.Reset();
	if (Source == Files)
	{
		TArray<FString> BodyVideos;
		FString FaceVideo;
		for (const FVideo& V : Videos) { if (V.bFace) { FaceVideo = V.Path; } else { BodyVideos.Add(V.Path); } }
		bProcessNext = bOwnJob = Tracker()->MakeSession(BodyVideos, FaceVideo, Name, HeightCm());
	}
	else { bOwnJob = Tracker()->ProcessSession(SessionDir, Name, HeightCm()); }
	RebuildQuality();
}

void SVidMocapPanel::OnSessionReady(const FString& Path)
{
	if (bFaceDrop) { bFaceDrop = false; if (bFaceOwnsStudio) { Studio()->StopStudio(); bFaceOwnsStudio = false; } return; }
	if (FaceStep == EFaceStep::Recording || FaceStep == EFaceStep::Arriving) { StopPlayback(); FaceSession = Path; FaceStep = EFaceStep::Working; return; }
	SessionDir = Path;
	const TArray<FString>& Warnings = Studio()->PeekState().LastWarnings;
	Message = Warnings.Num() ? FString::Join(Warnings, TEXT(" ")) + TEXT(" You can still press Process.") : FString(TEXT("Recording complete. Press Process."));
}

void SVidMocapPanel::OnFinished(bool bOk, const TArray<FString>& TakeFiles)
{
	const EVidMocapJob Job = Tracker()->GetJob();
	const bool bNext = bProcessNext, bMine = bOwnJob;
	bProcessNext = false;
	if (Job == EVidMocapJob::Devices)
	{
		Webcams.Reset();
		for (const FString& D : Tracker()->GetDevices()) { Webcams.Add(MakeShared<FString>(D)); }
		if (WebcamBox) { WebcamBox->RefreshOptions(); }
		return;
	}
	if (bFaceJob)
	{
		bFaceJob = false;
		if (FaceStep != EFaceStep::Working) { return; }
		if (bOk) { FinishFace(TakeFiles); return; }
		FaceSay(Tracker()->GetStatus(), true);
		FaceStep = !FaceSession.IsEmpty() && Studio()->GetPhase() != EPhase::Off ? EFaceStep::Camera : EFaceStep::Choose;
		FaceSession.Reset();
		return;
	}
	bOwnJob = false;
	if (Job == EVidMocapJob::Session) { RebuildQuality(); if (bOk) { Scroll->ScrollDescendantIntoView(QualityBox, true, EDescendantScrollDestination::Center); } }
	if (!bOk || !bMine) { return; }
	if (Job == EVidMocapJob::Export)
	{
		TArray<FString> Names;
		for (const FString& F : Tracker()->GetExportedFiles()) { Names.Add(FPaths::GetCleanFilename(F)); }
		Message = FString::Printf(TEXT("Exported %s to %s"), *FString::Join(Names, TEXT(" and ")), *ExportDir);
	}
	else if (Job == EVidMocapJob::MakeSession)
	{
		SessionDir = Tracker()->GetSessionPath();
		if (bNext) { bOwnJob = Tracker()->ProcessSession(SessionDir, Name, HeightCm()); }
	}
	else
	{
		if (Job == EVidMocapJob::Session) { bFaceFromSession = TakeFiles.ContainsByPredicate([](const FString& F) { return F.EndsWith(TEXT("_face.vmtake.json")); }); }
		Import(TakeFiles, Name);
	}
}

bool SVidMocapPanel::Import(const TArray<FString>& TakeFiles, const FString& Scene)
{
	TArray<FString> Made;
	for (const FString& File : TakeFiles)
	{
		const bool bIsBody = File.EndsWith(TEXT("_body.vmtake.json"));
		if (!bIsBody && !File.EndsWith(TEXT("_face.vmtake.json"))) { continue; }
		FPass& Pass = bIsBody ? Body : Face;
		UAnimSequence* Anim = UVidMocapEditorLibrary::ImportTake(File, Cast<USkeletalMesh>(Pass.Mesh.TryLoad()), Folder, FString::Printf(TEXT("AS_%s_%s"), *Scene, bIsBody ? TEXT("Body") : TEXT("Face")), bRootMotion, bHeadRotation);
		if (!Anim) { Message = TEXT("Import failed, see the Output Log (LogVidMocap)"); return false; }
		Pass.Anim = FSoftObjectPath(Anim);
		if (!UVidMocapEditorLibrary::SaveAsset(Anim)) { Message = FString::Printf(TEXT("Made %s, but it could not be saved"), *Anim->GetName()); return false; }
		Made.Add(Anim->GetName());
	}
	if (Made.Num()) { Message = FString::Printf(TEXT("Made and saved %s in %s"), *FString::Join(Made, TEXT(" and ")), *Folder); }
	return Made.Num() > 0;
}

AActor* SVidMocapPanel::FindCharacter() const
{
	for (FSelectionIterator It(*GEditor->GetSelectedActors()); It; ++It) { if (AActor* A = Cast<AActor>(*It)) { if (UVidMocapEditorLibrary::FindBodyComponent(A)) { return A; } } }
	AActor* Only = nullptr;
	if (UWorld* World = GEditor->GetEditorWorldContext().World())
	{
		for (TActorIterator<AVidMocapPerformer> It(World); It; ++It) { if (Only) { return nullptr; } Only = *It; }
	}
	return Only;
}

void SVidMocapPanel::AddCharacter()
{
	UWorld* World = GEditor->GetEditorWorldContext().World();
	AActor* Actor = World ? GEditor->AddActor(World->GetCurrentLevel(), AVidMocapPerformer::StaticClass(), FTransform::Identity) : nullptr;
	if (!Actor) { Message = TEXT("Could not add a character to this level"); return; }
	GEditor->SelectNone(false, true);
	GEditor->SelectActor(Actor, true, true);
	Message = FString::Printf(TEXT("Added %s in the middle of the level"), *Actor->GetActorLabel());
}

bool SVidMocapPanel::BuildCutsceneNow()
{
	CutsceneNote.Reset();
	auto Problem = [this](const TCHAR* Why) { CutsceneNote = Message = Why; return false; };
	AActor* Actor = FindCharacter();
	if (!Actor) { return Problem(TEXT("Select the character in the level first, or press Add character to level")); }
	UAnimSequence* FaceAnim = Cast<UAnimSequence>(Face.Anim.TryLoad());
	UAnimSequence* BodyAnim = Cast<UAnimSequence>(Body.Anim.TryLoad());
	if (!BodyAnim) { return Problem(TEXT("There is no body animation yet. Record or add a video first, or choose one above.")); }
	const FString Asset = TEXT("LS_") + Name;
	const bool bWithFace = bFaceFromSession && FaceAnim && UVidMocapEditorLibrary::FindFaceComponent(Actor);
	ULevelSequence* Sequence = UVidMocapEditorLibrary::BuildCutscene(Folder, Asset, Actor, BodyAnim, bWithFace ? FaceAnim : nullptr);
	if (!Sequence) { return Problem(TEXT("Failed, see the Output Log (LogVidMocap)")); }
	FaceSequence = FSoftObjectPath(Sequence);
	Message = UVidMocapEditorLibrary::SaveAsset(Sequence) ? FString::Printf(TEXT("Made and saved %s. Press Play in Sequencer. Save the level yourself when you added a character."), *Asset) : FString::Printf(TEXT("Made %s, but it could not be saved"), *Asset);
	GEditor->GetEditorSubsystem<UAssetEditorSubsystem>()->OpenEditorForAsset(Sequence);
	return true;
}

void SVidMocapPanel::ExportFbx(FPass& Pass)
{
	UAnimSequence* Anim = Cast<UAnimSequence>(Pass.Anim.TryLoad());
	if (!Anim) { Message = TEXT("Nothing to export yet"); return; }
	const FString File = ExportDir / Anim->GetName() + TEXT(".fbx");
	Message = UVidMocapEditorLibrary::ExportFbx(Anim, File, bExportMesh) ? FString::Printf(TEXT("Exported %s"), *File) : FString(TEXT("Export failed, see the Output Log (LogVidMocap)"));
}

void SVidMocapPanel::ExportBvh()
{
	TArray<FString> Takes;
	UAnimSequence* BodyAnim = Cast<UAnimSequence>(Body.Anim.TryLoad());
	for (UAnimSequence* A : { BodyAnim, Cast<UAnimSequence>(Face.Anim.TryLoad()) })
	{
		const FString File = UVidMocapEditorLibrary::FindTakeFile(A);
		if (!File.IsEmpty()) { Takes.Add(File); }
	}
	if (Takes.IsEmpty()) { Message = TEXT("The take file of this animation is gone. Process the recording again, or export FBX."); return; }
	Message.Reset();
	bOwnJob = Tracker()->ExportBvh(Takes, ExportDir / Name + TEXT(".bvh"));
}

ULevelSequence* SVidMocapPanel::FaceTarget() const { return Cast<ULevelSequence>(FaceSequence.TryLoad()); }

FString SVidMocapPanel::FaceScene() const
{
	FString S = FaceSequence.GetAssetName();
	S.RemoveFromStart(TEXT("LS_"));
	return S.IsEmpty() ? Name : S;
}

AActor* SVidMocapPanel::FindFaceActor(const ULevelSequence* Sequence) const
{
	UWorld* World = GEditor->GetEditorWorldContext().World();
	const UMovieScene* Scene = Sequence ? Sequence->GetMovieScene() : nullptr;
	if (!World || !Scene) { return nullptr; }
	TSet<FString> Bound;
	for (int32 i = 0; i < Scene->GetPossessableCount(); ++i) { if (!const_cast<UMovieScene*>(Scene)->GetPossessable(i).GetParent().IsValid()) { Bound.Add(const_cast<UMovieScene*>(Scene)->GetPossessable(i).GetName()); } }
	AActor* Found = nullptr;
	for (TActorIterator<AActor> It(World); It; ++It)
	{
		if (!Bound.Contains(It->GetActorLabel()) || !UVidMocapEditorLibrary::FindFaceComponent(*It)) { continue; }
		if (It->IsSelected()) { return *It; }
		if (!Found) { Found = *It; }
	}
	return Found;
}

FString SVidMocapPanel::WhyNoFace() const
{
	if (FaceSequence.IsNull()) { return Body.Anim.IsNull() ? TEXT("Choose the cutscene that gets the face, or make one first with Build cutscene.") : TEXT("Press Build cutscene first, or choose a cutscene here."); }
	const ULevelSequence* Sequence = FaceTarget();
	if (!Sequence) { return TEXT("This cutscene cannot be opened. Choose another one."); }
	return FindFaceActor(Sequence) ? FString() : FString(TEXT("The open level has no character with a face for this cutscene. Open the level it was made in."));
}

void SVidMocapPanel::RebuildFaceSources()
{
	const TSharedPtr<FFaceSource> Old = FaceSource;
	FaceSources.Reset();
	if (!Face.Anim.IsNull()) { FaceSources.Add(MakeShared<FFaceSource>(FFaceSource{ EFaceKind::Animation, 0, FString::Printf(TEXT("Existing animation: %s"), *Face.Anim.GetAssetName()) })); }
	FaceSources.Add(MakeShared<FFaceSource>(FFaceSource{ EFaceKind::Phone, 0, TEXT("Record with a phone") }));
	for (const FString& D : Tracker()->GetDevices())
	{
		FString Index, Label;
		if (D.Split(TEXT(":"), &Index, &Label)) { FaceSources.Add(MakeShared<FFaceSource>(FFaceSource{ EFaceKind::Webcam, FCString::Atoi(*Index), TEXT("Record with ") + Label.TrimStartAndEnd() })); }
	}
	FaceSources.Add(MakeShared<FFaceSource>(FFaceSource{ EFaceKind::File, 0, TEXT("Use a video file") }));
	const TSharedPtr<FFaceSource>* Same = Old ? FaceSources.FindByPredicate([&Old](const TSharedPtr<FFaceSource>& S) { return S->Kind == Old->Kind && S->Index == Old->Index; }) : nullptr;
	FaceSource = Same ? *Same : FaceSources[0];
	if (FaceBox) { FaceBox->RefreshOptions(); FaceBox->SetSelectedItem(FaceSource); }
}

void SVidMocapPanel::OpenFace()
{
	CutsceneNote.Reset();
	if (FaceStep == EFaceStep::Closed)
	{
		// The cutscene that is open in Sequencer is the one the user is looking at.
		if (const ULevelSequence* Open = ULevelSequenceEditorBlueprintLibrary::GetCurrentLevelSequence()) { FaceSequence = FSoftObjectPath(Open); }
		else if (FaceSequence.IsNull())
		{
			const FString Path = Folder / TEXT("LS_") + Name;
			if (FPackageName::DoesPackageExist(Path)) { FaceSequence = FSoftObjectPath(Path + TEXT(".LS_") + Name); }
		}
		FaceStep = EFaceStep::Choose;
		FaceSay(FString());
		RebuildFaceSources();
	}
	Scroll->ScrollToStart();
}

void SVidMocapPanel::CloseFace()
{
	StopPlayback();
	const EPhase Phase = Studio()->GetPhase();
	if (FaceStep == EFaceStep::Recording || FaceStep == EFaceStep::Arriving)
	{
		if (Phase == EPhase::Recording || Phase == EPhase::Countdown) { Studio()->StopRecording(); }
		// The footage stays on disk, but it is not added. Without footage there is nothing to wait for.
		bFaceDrop = Phase != EPhase::Countdown;
		if (!bFaceDrop && bFaceOwnsStudio) { bFaceTurnOff = true; }
	}
	else if (bFaceOwnsStudio) { Studio()->StopStudio(); bFaceOwnsStudio = false; }
	else if (FaceUsb != INDEX_NONE && Phase == EPhase::Ready) { Studio()->SetUsbCamera(FaceUsb, false); }
	if (bFaceJob) { Tracker()->Stop(); }
	FaceUsb = INDEX_NONE;
	FaceSession.Reset(); FaceCamera.Reset();
	FaceStep = EFaceStep::Closed;
}

void SVidMocapPanel::FaceAction()
{
	UE_LOG(LogVidMocapTracker, Display, TEXT("Face layer: button pressed in step %d"), (int32)FaceStep);
	if (FaceStep == EFaceStep::Recording) { Studio()->StopRecording(); return; }
	if (!FaceSource) { return; }
	const FString Why = WhyNoFace();
	if (!Why.IsEmpty()) { FaceSay(Why, true); return; }
	FaceSay(FString());
	if (FaceStep == EFaceStep::Camera)
	{
		const FVidMocapCamera* C = Camera(FaceCamera);
		if (!C || !C->bConnected || !C->bReady || Studio()->GetPhase() != EPhase::Ready) { return; }		// the line next to the button says what is missing
		WatchFaceCamera();		// the role goes out before the recording starts
		FacePlayStart = -1.f;
		if (bFacePlayAlong) { ULevelSequenceEditorBlueprintLibrary::OpenLevelSequence(FaceTarget()); }
		if (Studio()->StartRecording(FaceScene() + TEXT("_Face"), 0.f, (float)Countdown)) { FaceStep = EFaceStep::Recording; bFaceDrop = false; }
		else { FaceSay(Studio()->GetError(), true); }
		return;
	}
	if (FaceStep != EFaceStep::Choose) { return; }
	if (FaceSource->Kind == EFaceKind::Animation)
	{
		UAnimSequence* Anim = Cast<UAnimSequence>(Face.Anim.TryLoad());
		if (Anim) { ApplyFace(Anim); } else { FaceSay(TEXT("The face animation cannot be opened. Choose another one above."), true); }
	}
	else if (FaceSource->Kind == EFaceKind::File)
	{
		if (Tracker()->IsRunning()) { FaceSay(TEXT("Another job is still running, wait for it."), true); return; }
		const TArray<FString> Picked = PickVideos(false, FPaths::GetPath(Face.Video));
		if (Picked.IsEmpty()) { return; }
		Face.Video = Picked[0];
		if (!Tracker()->TrackVideo(TEXT("face"), Face.Video, FaceScene())) { FaceSay(Tracker()->GetStatus(), true); return; }
		bFaceJob = true; FaceSession.Reset(); FaceStep = EFaceStep::Working;
	}
	else
	{
		const bool bWasOff = Studio()->GetPhase() == EPhase::Off;
		if (!Studio()->StartStudio()) { FaceSay(Studio()->GetError(), true); return; }
		bFaceOwnsStudio |= bWasOff;
		FaceCamera.Reset(); FaceSeen.Reset();
		for (const FVidMocapCamera& C : Studio()->PeekState().Cameras) { FaceSeen.Add(C.Id); }
		FaceStep = EFaceStep::Camera;
	}
}

/** Follows the camera that joined last, and gives it the role Face. */
void SVidMocapPanel::WatchFaceCamera()
{
	if (Studio()->GetPhase() != EPhase::Ready) { return; }
	const FString Type = FaceSource->Kind == EFaceKind::Webcam ? TEXT("usb") : TEXT("phone");
	if (Type == TEXT("usb") && FaceUsb != FaceSource->Index)
	{
		const FVidMocapUsbDevice* Have = nullptr;
		const TArray<FVidMocapUsbDevice> Devices = Studio()->GetUsbCameras();
		if (Devices.IsEmpty()) { return; }		// the list is still on its way
		Have = Devices.FindByPredicate([this](const FVidMocapUsbDevice& D) { return D.Index == FaceSource->Index; });
		if (!Have) { FaceSay(TEXT("This camera is not connected any more."), true); return; }
		FaceUsb = FaceSource->Index;
		if (!Have->bEnabled) { Studio()->SetUsbCamera(FaceUsb, true); }
	}
	const TArray<FVidMocapCamera> Cameras = Studio()->PeekState().Cameras;
	FString Best = Camera(FaceCamera) ? FaceCamera : FString();
	const bool bKeep = !Best.IsEmpty();
	for (const FVidMocapCamera& C : Cameras)
	{
		if (C.Type != Type) { continue; }
		if (!FaceSeen.Contains(C.Id)) { FaceSeen.Add(C.Id); Best = C.Id; }
		else if (!bKeep && (Best.IsEmpty() || C.Role == TEXT("face") || (Type == TEXT("usb") && FaceSource->Label.Contains(C.Label)))) { Best = C.Id; }
	}
	FaceCamera = Best;
	for (const FVidMocapCamera& C : Cameras)
	{
		const TCHAR* Role = C.Id == FaceCamera ? TEXT("face") : TEXT("body");
		if (!FaceCamera.IsEmpty() && C.Role != Role) { Studio()->SetCamera(C.Id, C.Label, Role); }
	}
}

void SVidMocapPanel::PlayAlong()
{
	ULevelSequence* Sequence = FaceTarget();
	if (!Sequence) { return; }
	const UMovieScene* Scene = Sequence->GetMovieScene();
	const TRange<FFrameNumber> Range = Scene->GetPlaybackRange();
	FacePlayFrom = (float)Scene->GetTickResolution().AsSeconds(Range.GetLowerBoundValue());
	FacePlayLength = (float)Scene->GetTickResolution().AsSeconds(Range.Size<FFrameNumber>());
	FaceLoop = (int32)ULevelSequenceEditorBlueprintLibrary::GetLoopMode();
	ULevelSequenceEditorBlueprintLibrary::SetLoopMode(SLM_NoLoop);
	ULevelSequenceEditorBlueprintLibrary::SetGlobalPosition(FMovieSceneSequencePlaybackParams(FFrameTime(Range.GetLowerBoundValue()), EUpdatePositionMethod::Jump), EMovieSceneTimeUnit::TickResolution);
	ULevelSequenceEditorBlueprintLibrary::Play();
	FacePlayStart = Studio()->GetElapsed();
}

void SVidMocapPanel::StopPlayback()
{
	if (FacePlayLength <= 0.f) { return; }
	FacePlayLength = 0.f;
	ULevelSequenceEditorBlueprintLibrary::Pause();
	ULevelSequenceEditorBlueprintLibrary::SetLoopMode((ESequencerLoopMode)FaceLoop);
}

/** A core ticker and not a Slate timer: Sequencer may cover this tab while the face is recorded. */
bool SVidMocapPanel::TickFace(float)
{
	const EPhase Phase = Studio()->GetPhase();
	if (bFaceTurnOff && Phase == EPhase::Ready) { bFaceTurnOff = false; if (FaceStep == EFaceStep::Closed) { Studio()->StopStudio(); bFaceOwnsStudio = false; } }
	const bool bUsesStudio = FaceStep == EFaceStep::Camera || FaceStep == EFaceStep::Recording || FaceStep == EFaceStep::Arriving;
	if (bUsesStudio && (Phase == EPhase::Off || Phase == EPhase::Stopping))
	{
		StopPlayback();
		FaceSay(Studio()->GetError().IsEmpty() ? FString(TEXT("The cameras were turned off.")) : Studio()->GetError(), true);
		FaceStep = EFaceStep::Choose; bFaceOwnsStudio = false; FaceUsb = INDEX_NONE;
		return true;
	}
	if (FaceStep == EFaceStep::Camera) { WatchFaceCamera(); }
	else if (FaceStep == EFaceStep::Recording)
	{
		if (Phase == EPhase::Recording)
		{
			if (bFacePlayAlong && FacePlayStart < 0.f) { PlayAlong(); }
			else if (FacePlayLength > 0.f && Studio()->GetElapsed() > FacePlayStart + FacePlayLength + 0.5f) { StopPlayback(); Studio()->StopRecording(); }
		}
		else if (Phase == EPhase::Uploading) { StopPlayback(); FaceStep = EFaceStep::Arriving; }
		else if (Phase == EPhase::Ready) { StopPlayback(); FaceStep = EFaceStep::Camera; if (!Studio()->GetError().IsEmpty()) { FaceSay(Studio()->GetError(), true); } }
	}
	// Stopped during the countdown: there is no recording to wait for. With one, OnSessionReady has already moved on.
	else if (FaceStep == EFaceStep::Arriving && Phase == EPhase::Ready) { FaceStep = EFaceStep::Camera; }
	else if (FaceStep == EFaceStep::Working && !FaceSession.IsEmpty() && !bFaceJob && !Tracker()->IsRunning())
	{
		bFaceJob = Tracker()->ProcessSession(FaceSession, FaceScene(), 0.f, TEXT("face"));
		if (!bFaceJob) { FaceSay(Tracker()->GetStatus(), true); FaceSession.Reset(); FaceStep = Phase == EPhase::Off ? EFaceStep::Choose : EFaceStep::Camera; }
	}
	return true;
}

void SVidMocapPanel::FinishFace(const TArray<FString>& TakeFiles)
{
	const bool bRecorded = !FaceSession.IsEmpty();
	// Both clocks are known, so a face that was acted to the playing cutscene lands in the right place by itself.
	if (bRecorded && FacePlayStart >= 0.f) { FaceOffset = FacePlayFrom + UVidMocapTrackerSubsystem::GetFaceStart(FaceSession) - FacePlayStart; }
	FaceSession.Reset();
	FaceStep = bRecorded && Studio()->GetPhase() != EPhase::Off ? EFaceStep::Camera : EFaceStep::Choose;
	if (!TakeFiles.ContainsByPredicate([](const FString& F) { return F.EndsWith(TEXT("_face.vmtake.json")); })) { FaceSay(TEXT("No face was found in this video. Fill the picture with the face, with even light, and try again."), true); return; }
	if (!Import(TakeFiles, FaceScene())) { FaceSay(Message, true); return; }
	ApplyFace(Cast<UAnimSequence>(Face.Anim.TryLoad()));
}

bool SVidMocapPanel::ApplyFace(UAnimSequence* Anim)
{
	ULevelSequence* Sequence = FaceTarget();
	AActor* Actor = FindFaceActor(Sequence);
	bFaceApplied = Sequence && Actor && Anim && UVidMocapEditorLibrary::SetFaceLayer(Sequence, Actor, Anim, FaceOffset);
	if (!bFaceApplied) { const FString Why = WhyNoFace(); FaceSay(Why.IsEmpty() ? FString(TEXT("The face could not be added, see the Output Log (LogVidMocap).")) : Why, true); return false; }
	const bool bSaved = UVidMocapEditorLibrary::SaveAsset(Sequence);
	GEditor->GetEditorSubsystem<UAssetEditorSubsystem>()->OpenEditorForAsset(Sequence);
	ULevelSequenceEditorBlueprintLibrary::RefreshCurrentLevelSequence();
	FaceSay(FString::Printf(TEXT("Added %s to %s%s. Play it in Sequencer. Early or late? Change Face offset. Not happy? Record again."), *Anim->GetName(), *Sequence->GetName(), bSaved ? TEXT("") : TEXT(", but it could not be saved")), !bSaved);
	Message.Reset();
	return true;
}

TSharedRef<SWidget> SVidMocapPanel::BuildFace()
{
	auto Has = [this] { const FVidMocapCamera* C = Camera(FaceCamera); return C && C->bConnected && C->bReady; };
	auto InCamera = [this] { return FaceStep == EFaceStep::Camera || FaceStep == EFaceStep::Recording || FaceStep == EFaceStep::Arriving; };
	return SNew(SBorder).Padding(10).BorderImage(FAppStyle::GetBrush("Brushes.Recessed"))
	.Visibility_Lambda([this] { return FaceStep == EFaceStep::Closed ? EVisibility::Collapsed : EVisibility::Visible; })
	[
		SNew(SVerticalBox)
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 6)[SNew(STextBlock).Text(LOCTEXT("FaceTitle2", "Face layer")).Font(FCoreStyle::GetDefaultFontStyle("Bold", 11))]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 2)
		[
			SNew(SBox).IsEnabled_Lambda([this] { return FaceStep == EFaceStep::Choose || FaceStep == EFaceStep::Camera; })
			[Row(LOCTEXT("FaceSeq", "Cutscene"), AssetPicker(ULevelSequence::StaticClass(), FaceSequence))]
		]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 2)
		[
			Row(LOCTEXT("FaceFrom", "What films the face?"), SAssignNew(FaceBox, SComboBox<TSharedPtr<FFaceSource>>).OptionsSource(&FaceSources)
				.IsEnabled_Lambda([this] { return FaceStep == EFaceStep::Choose || FaceStep == EFaceStep::Camera; })
				.OnComboBoxOpening_Lambda([this] { RebuildFaceSources(); })
				.OnGenerateWidget_Lambda([](TSharedPtr<FFaceSource> S) { return SNew(STextBlock).Text(T(S->Label)); })
				.OnSelectionChanged_Lambda([this](TSharedPtr<FFaceSource> S, ESelectInfo::Type How)
				{
					if (!S || How == ESelectInfo::Direct) { return; }
					FaceSource = S; FaceSay(FString());
					if (FaceUsb != INDEX_NONE && FaceUsb != S->Index && Studio()->GetPhase() == EPhase::Ready) { Studio()->SetUsbCamera(FaceUsb, false); }
					FaceUsb = INDEX_NONE; FaceCamera.Reset();
					FaceStep = EFaceStep::Choose;
				})
				[SNew(STextBlock).Text_Lambda([this] { return FaceSource ? T(FaceSource->Label) : FText(); })])
		]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 6)
		[
			SNew(SHorizontalBox).Visibility_Lambda([InCamera] { return InCamera() ? EVisibility::Visible : EVisibility::Collapsed; })
			+ SHorizontalBox::Slot().AutoWidth().Padding(0, 0, 12, 0)
			[
				SNew(SBox).WidthOverride(150.f).HeightOverride(150.f).Visibility_Lambda([this] { return FaceSource && FaceSource->Kind == EFaceKind::Phone && !Camera(FaceCamera) ? EVisibility::Visible : EVisibility::Collapsed; })
				[SNew(SScaleBox).Stretch(EStretch::ScaleToFit)[SNew(SImage).Image_Lambda([]() -> const FSlateBrush* { const FSlateBrush* B = Studio()->GetQrBrush(); return B ? B : FAppStyle::GetBrush("NoBrush"); })]]
			]
			+ SHorizontalBox::Slot().AutoWidth().Padding(0, 0, 12, 0)
			[
				SNew(SBox).WidthOverride(240.f).HeightOverride(150.f).Visibility_Lambda([this] { return Camera(FaceCamera) ? EVisibility::Visible : EVisibility::Collapsed; })
				[SNew(SScaleBox).Stretch(EStretch::ScaleToFit)[SNew(SImage).Image_Lambda([this]() -> const FSlateBrush* { const FSlateBrush* B = Studio()->GetThumbBrush(FaceCamera); return B ? B : FAppStyle::GetBrush("NoBrush"); })]]
			]
			+ SHorizontalBox::Slot().FillWidth(1.f)
			[
				SNew(SVerticalBox)
				+ SVerticalBox::Slot().AutoHeight()[SAssignNew(FaceCameraList, SWrapBox).UseAllottedSize(true)]
				+ SVerticalBox::Slot().AutoHeight().Padding(0, 4)[Hint(LOCTEXT("FaceTips", "Fill the picture with the face, in even light. Start with a relaxed face for a second."))]
				+ SVerticalBox::Slot().AutoHeight().Padding(0, 4)[Check(LOCTEXT("FacePlay", "Play the cutscene while recording, and stop at its end"), bFacePlayAlong)]
			]
		]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 4, 0, 0)
		[
			SNew(SHorizontalBox)
			+ SHorizontalBox::Slot().AutoWidth()
			[
				SNew(SButton).ButtonStyle(Primary()).ContentPadding(FMargin(20, 5))
				.Text_Lambda([this, Has]
				{
					switch (FaceStep)
					{
					case EFaceStep::Camera: return Has() && Studio()->GetPhase() == EPhase::Ready ? LOCTEXT("FaceRec", "Record face") : LOCTEXT("FaceWait", "Waiting for the camera");
					case EFaceStep::Recording: return LOCTEXT("RecStop", "Stop");
					case EFaceStep::Arriving: case EFaceStep::Working: return LOCTEXT("FaceBusy", "Working...");
					default: break;
					}
					switch (FaceSource ? FaceSource->Kind : EFaceKind::Phone)
					{
					case EFaceKind::Animation: return LOCTEXT("FaceAdd", "Add to cutscene");
					case EFaceKind::File: return LOCTEXT("FaceFile", "Choose video and add");
					case EFaceKind::Webcam: return LOCTEXT("FaceCamOn", "Turn camera on");
					default: return LOCTEXT("FaceCode", "Show code for the phone");
					}
				})
				// Never disabled: Slate ignores a click on a button that was grey until now when the mouse has not moved since.
				.OnClicked_Lambda([this] { FaceAction(); return FReply::Handled(); })
			]
			+ SHorizontalBox::Slot().AutoWidth().Padding(6, 0)
			[
				SNew(SButton).ContentPadding(FMargin(12, 5)).Text_Lambda([this] { return FaceStep == EFaceStep::Choose || FaceStep == EFaceStep::Camera ? LOCTEXT("FaceClose", "Close") : LOCTEXT("Cancel", "Cancel"); })
				.OnClicked_Lambda([this] { CloseFace(); return FReply::Handled(); })
			]
			+ SHorizontalBox::Slot().FillWidth(1.f).VAlign(VAlign_Center).Padding(8, 0)
			[
				SNew(STextBlock).AutoWrapText(true)
				.Text_Lambda([this, Has]
				{
					if (!FaceNote.IsEmpty()) { return T(FaceNote); }
					if (FaceStep == EFaceStep::Working) { return T(Tracker()->GetStatus()); }
					if (FaceStep == EFaceStep::Recording && Studio()->GetPhase() == EPhase::Recording) { return FText::Format(LOCTEXT("FaceTime", "Recording: {0} s"), FMath::FloorToInt(Studio()->GetElapsed())); }
					if (FaceStep == EFaceStep::Camera && Studio()->GetPhase() == EPhase::Ready)
					{
						if (Has()) { return LOCTEXT("FaceGo", "Ready. Press Record face."); }
						if (const FVidMocapCamera* C = Camera(FaceCamera)) { return T(C->Warning()); }
						return FaceSource && FaceSource->Kind == EFaceKind::Phone ? LOCTEXT("FaceScan", "Scan this code with the phone and tap Start camera. It must be on the same Wi-Fi as this PC.") : LOCTEXT("FaceOpen", "Opening the camera...");
					}
					if (FaceStep != EFaceStep::Choose) { return T(Studio()->GetStatus()); }
					const FString Why = WhyNoFace();
					return Why.IsEmpty() ? LOCTEXT("FaceKeep", "Only the face changes, the body stays as it is.") : T(Why);
				})
				.ColorAndOpacity_Lambda([this] { return (FaceNote.IsEmpty() ? FaceStep == EFaceStep::Choose && !WhyNoFace().IsEmpty() : bFaceProblem) ? FSlateColor(Orange) : FSlateColor::UseForeground(); })
			]
		]
	];
}

#undef LOCTEXT_NAMESPACE
