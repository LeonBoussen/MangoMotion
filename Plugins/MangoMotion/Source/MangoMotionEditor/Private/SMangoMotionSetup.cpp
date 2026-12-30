// Copyright 2026 Leon Boussen. All Rights Reserved.
#include "SMangoMotionSetup.h"
#include "MangoMotionHome.h"
#include "MangoMotionSetup.h"
#include "DesktopPlatformModule.h"
#include "Editor.h"
#include "Framework/Application/SlateApplication.h"
#include "Misc/Paths.h"
#include "Styling/AppStyle.h"
#include "Widgets/Images/SThrobber.h"
#include "Widgets/Input/SButton.h"
#include "Widgets/Input/SCheckBox.h"
#include "Widgets/Input/SEditableTextBox.h"
#include "Widgets/Layout/SBorder.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/Layout/SExpandableArea.h"
#include "Widgets/Layout/SScrollBox.h"
#include "Widgets/Notifications/SProgressBar.h"
#include "Widgets/SBoxPanel.h"
#include "Widgets/Text/STextBlock.h"

#define LOCTEXT_NAMESPACE "MangoMotionSetup"

namespace
{
	const FLinearColor SetupOrange(1.f, 0.55f, 0.1f);
	EVisibility ShowIf(bool b) { return b ? EVisibility::Visible : EVisibility::Collapsed; }
	TSharedRef<STextBlock> Quiet(const TAttribute<FText>& Text) { return SNew(STextBlock).Text(Text).AutoWrapText(true).ColorAndOpacity(FSlateColor::UseSubduedForeground()); }
}

UMangoMotionSetupSubsystem* SMangoMotionSetup::Setup() { return GEditor->GetEditorSubsystem<UMangoMotionSetupSubsystem>(); }
bool SMangoMotionSetup::IsRunning() { return Setup()->GetState() == EMangoMotionSetupState::Running; }

void SMangoMotionSetup::Construct(const FArguments& Args)
{
	OnBack = Args._OnBack;
	Reset();
	ChildSlot
	[
		SNew(SScrollBox)
		+ SScrollBox::Slot().Padding(8)
		[
			SNew(SBorder).Padding(FMargin(16, 12, 16, 16)).BorderImage(FAppStyle::GetBrush("ToolPanel.GroupBorder"))
			[
				SNew(SVerticalBox)
				+ SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 8)
				[
					SNew(STextBlock).Font(FCoreStyle::GetDefaultFontStyle("Bold", 14))
					.Text_Lambda([] { return Setup()->GetState() == EMangoMotionSetupState::Outdated ? LOCTEXT("TitleOld", "Mango Motion needs an update of its tracker") : LOCTEXT("Title", "Set up Mango Motion"); })
				]
				+ SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 6)[SNew(STextBlock).AutoWrapText(true).Text(this, &SMangoMotionSetup::Intro)]
				+ SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 12)
				[
					Quiet(LOCTEXT("Once", "These files do the tracking on this PC. You need them once: all your Unreal projects share them, and nothing is added to your project."))
				]
				+ SVerticalBox::Slot().AutoHeight()[SNew(SBox).IsEnabled_Lambda([] { return !IsRunning(); })[BuildChoices()]]
				+ SVerticalBox::Slot().AutoHeight()[BuildProgress()]
			]
		]
	];
}

void SMangoMotionSetup::Reset()
{
	const FMangoMotionHome Home = FMangoMotionHome::Find();
	bFixed = Home.IsFixed();
	Folder = Home.Dir.IsEmpty() ? FMangoMotionHome::Suggest() : Home.Dir;
	bGpu = bHasGpu = Setup()->HasGpuModel();
	CheckFolder();
}

FText SMangoMotionSetup::Intro() const
{
	const bool bOwn = !OwnPython.TrimStartAndEnd().IsEmpty();
	return FText::Format(LOCTEXT("Intro", "Set up downloads {0}: {1}the tracking software (from PyPI) and the tracking models (from Google{2}). Nothing is downloaded before you press the button."),
		bGpu ? LOCTEXT("SizeGpu", "about 4 GB") : LOCTEXT("Size", "about 1 GB"), bOwn ? FText() : LOCTEXT("Python", "Python (from GitHub), "), bGpu ? LOCTEXT("Hugging", " and Hugging Face") : FText());
}

void SMangoMotionSetup::CheckFolder()
{
	FolderProblem = FMangoMotionHome::WhyNot(Folder, bGpu);
	const uint64 Free = FMangoMotionHome::FreeSpace(Folder);
	FolderNote = Free ? FString::Printf(TEXT("%s has %llu GB free."), *Folder.Left(2).ToUpper(), Free >> 30) : FString();
}

void SMangoMotionSetup::Browse()
{
	FString Picked, Start = Folder;
	while (!Start.IsEmpty() && !FPaths::DirectoryExists(Start)) { Start = FPaths::GetPath(Start); }
	IDesktopPlatform* Desktop = FDesktopPlatformModule::Get();
	if (!Desktop || !Desktop->OpenDirectoryDialog(FSlateApplication::Get().FindBestParentWindowHandleForDialogs(AsShared()), TEXT("Where should the tracker go?"), Start, Picked)) { return; }
	Folder = FMangoMotionHome::Tidy(Picked);
	CheckFolder();
}

void SMangoMotionSetup::BrowsePython()
{
	TArray<FString> Picked;
	IDesktopPlatform* Desktop = FDesktopPlatformModule::Get();
	if (Desktop && Desktop->OpenFileDialog(FSlateApplication::Get().FindBestParentWindowHandleForDialogs(AsShared()), TEXT("Choose python.exe of Python 3.12"), FPaths::GetPath(OwnPython), TEXT(""), TEXT("Python|python.exe"), EFileDialogFlags::None, Picked) && Picked.Num())
	{
		OwnPython = FPaths::ConvertRelativePathToFull(Picked[0]);
	}
}

TSharedRef<SWidget> SMangoMotionSetup::BuildChoices()
{
	return SNew(SVerticalBox)
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 4)[SNew(STextBlock).Text(LOCTEXT("Where", "Where should it go?")).Font(FCoreStyle::GetDefaultFontStyle("Bold", 10))]
		+ SVerticalBox::Slot().AutoHeight()
		[
			SNew(SHorizontalBox)
			+ SHorizontalBox::Slot().FillWidth(1.f)
			[
				SNew(SEditableTextBox).IsReadOnly_Lambda([this] { return bFixed; }).Text_Lambda([this] { return FText::FromString(Folder); })
				.ToolTipText(LOCTEXT("WhereTip", "Any drive with enough space. Keep the path short and plain, for example D:/MangoMotion."))
				.OnTextChanged_Lambda([this](const FText& V) { Folder = V.ToString().TrimStartAndEnd().TrimQuotes(); FPaths::NormalizeDirectoryName(Folder); CheckFolder(); })
			]
			+ SHorizontalBox::Slot().AutoWidth().Padding(6, 0, 0, 0)[SNew(SButton).Text(LOCTEXT("Browse", "Browse")).IsEnabled_Lambda([this] { return !bFixed; }).OnClicked_Lambda([this] { Browse(); return FReply::Handled(); })]
		]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 4, 0, 0)
		[
			SNew(STextBlock).AutoWrapText(true)
			.Text_Lambda([this] { return FText::FromString(FolderProblem.IsEmpty() ? FolderNote : FolderProblem); })
			.ColorAndOpacity_Lambda([this] { return FolderProblem.IsEmpty() ? FSlateColor::UseSubduedForeground() : FSlateColor(SetupOrange); })
		]
		+ SVerticalBox::Slot().AutoHeight()
		[
			SNew(SBox).Visibility_Lambda([this] { return ShowIf(bFixed); })
			[
				Quiet(TAttribute<FText>::CreateLambda([]
				{
					return FMangoMotionHome::Find().From == FMangoMotionHome::EFrom::Environment ? LOCTEXT("FixedEnv", "The environment variable MANGOMOTION_HOME on this PC sets this folder.")
						: LOCTEXT("FixedSetting", "This project sets the folder: Project Settings > Plugins > Mango Motion > Tracker folder. Empty that to choose here.");
				}))
			]
		]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 14, 0, 0)
		[
			SNew(SCheckBox).IsEnabled_Lambda([this] { return !bHasGpu; })
			.IsChecked_Lambda([this] { return bGpu ? ECheckBoxState::Checked : ECheckBoxState::Unchecked; })
			.OnCheckStateChanged_Lambda([this](ECheckBoxState S) { bGpu = S == ECheckBoxState::Checked; CheckFolder(); })
			[
				SNew(STextBlock).AutoWrapText(true).Text_Lambda([this] { return bHasGpu ? LOCTEXT("GpuHave", "Extra body model for NVIDIA graphics cards (already installed)") : LOCTEXT("Gpu", "Also install the extra body model for NVIDIA graphics cards (optional, 3 GB more)"); })
			]
		]
		+ SVerticalBox::Slot().AutoHeight().Padding(24, 4, 0, 0)
		[
			SNew(STextBlock).AutoWrapText(true).Text(LOCTEXT("GpuWarn", "Part of the data that this model learned from is for research only. Do not use it for commercial work before you have checked that. Mango Motion works without it."))
			.ColorAndOpacity_Lambda([this] { return bGpu ? FSlateColor(SetupOrange) : FSlateColor::UseSubduedForeground(); })
		]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 12, 0, 0)
		[
			SNew(SExpandableArea).InitiallyCollapsed(true).AreaTitle(LOCTEXT("Advanced", "Advanced")).Padding(8).BodyContent()
			[
				SNew(SVerticalBox)
				+ SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 4)[SNew(STextBlock).Text(LOCTEXT("Own", "Use my own Python 3.12"))]
				+ SVerticalBox::Slot().AutoHeight()
				[
					SNew(SHorizontalBox)
					+ SHorizontalBox::Slot().FillWidth(1.f)[SNew(SEditableTextBox).HintText(LOCTEXT("OwnHint", "Empty: Python is downloaded for you")).Text_Lambda([this] { return FText::FromString(OwnPython); }).OnTextChanged_Lambda([this](const FText& V) { OwnPython = V.ToString().TrimStartAndEnd().TrimQuotes(); })]
					+ SHorizontalBox::Slot().AutoWidth().Padding(6, 0, 0, 0)[SNew(SButton).Text(LOCTEXT("OwnBrowse", "Find python.exe")).OnClicked_Lambda([this] { BrowsePython(); return FReply::Handled(); })]
				]
				+ SVerticalBox::Slot().AutoHeight().Padding(0, 4, 0, 0)[Quiet(LOCTEXT("OwnWhy", "Then no Python is downloaded. It must be the 64-bit version of Python 3.12 from python.org. Your Python itself is not changed."))]
			]
		];
}

TSharedRef<SWidget> SMangoMotionSetup::BuildProgress()
{
	return SNew(SVerticalBox)
		// What went wrong
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 14, 0, 0)
		[
			SNew(SBorder).Padding(10).BorderImage(FAppStyle::GetBrush("Brushes.Recessed")).Visibility_Lambda([] { return ShowIf(!IsRunning() && !Setup()->GetError().IsEmpty()); })
			[
				SNew(SVerticalBox)
				+ SVerticalBox::Slot().AutoHeight()[SNew(STextBlock).AutoWrapText(true).Font(FCoreStyle::GetDefaultFontStyle("Bold", 10)).ColorAndOpacity(SetupOrange).Text_Lambda([] { return FText::FromString(Setup()->GetError()); })]
				+ SVerticalBox::Slot().AutoHeight().Padding(0, 4, 0, 0)[SNew(STextBlock).AutoWrapText(true).Text_Lambda([] { return FText::FromString(Setup()->GetFix()); })]
			]
		]
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 14, 0, 0)
		[
			SNew(STextBlock).AutoWrapText(true).Text(LOCTEXT("Cancelled", "Cancelled. Everything downloaded so far is kept: Set up continues with it.")).Visibility_Lambda([] { return ShowIf(!IsRunning() && Setup()->WasCancelled()); })
		]
		// Working
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 16, 0, 0)
		[
			SNew(SVerticalBox).Visibility_Lambda([] { return ShowIf(IsRunning()); })
			+ SVerticalBox::Slot().AutoHeight()
			[
				SNew(SHorizontalBox)
				+ SHorizontalBox::Slot().AutoWidth().VAlign(VAlign_Center).Padding(0, 0, 10, 0)[SNew(SCircularThrobber).Radius(8.f)]
				+ SHorizontalBox::Slot().FillWidth(1.f).VAlign(VAlign_Center)[SNew(STextBlock).AutoWrapText(true).Text_Lambda([] { return FText::FromString(Setup()->GetStep()); })]
				+ SHorizontalBox::Slot().AutoWidth().VAlign(VAlign_Center).Padding(10, 0)[SNew(STextBlock).Text_Lambda([] { return FText::AsPercent(Setup()->GetProgress()); })]
				+ SHorizontalBox::Slot().AutoWidth()[SNew(SButton).ContentPadding(FMargin(12, 5)).Text(LOCTEXT("Cancel", "Cancel")).OnClicked_Lambda([] { Setup()->CancelSetup(); return FReply::Handled(); })]
			]
			+ SVerticalBox::Slot().AutoHeight().Padding(0, 8)[SNew(SBox).HeightOverride(8.f)[SNew(SProgressBar).Percent_Lambda([]() -> TOptional<float> { return Setup()->GetProgress(); })]]
			+ SVerticalBox::Slot().AutoHeight()[Quiet(LOCTEXT("Wait", "This takes a few minutes, longer on a slow connection. You can keep working, but leave Unreal open."))]
		]
		// Start
		+ SVerticalBox::Slot().AutoHeight().Padding(0, 8, 0, 0)
		[
			SNew(SHorizontalBox).Visibility_Lambda([] { return ShowIf(!IsRunning()); })
			+ SHorizontalBox::Slot().AutoWidth()
			[
				SNew(SButton).ButtonStyle(&FAppStyle::Get().GetWidgetStyle<FButtonStyle>("PrimaryButton")).ContentPadding(FMargin(24, 6))
				.Text_Lambda([] { return Setup()->GetError().IsEmpty() ? LOCTEXT("Go", "Set up") : LOCTEXT("Again", "Try again"); })
				.IsEnabled_Lambda([this] { return FolderProblem.IsEmpty(); })
				.OnClicked_Lambda([this] { CheckFolder(); if (FolderProblem.IsEmpty()) { Setup()->StartSetup(Folder, bGpu, OwnPython); } return FReply::Handled(); })
			]
			+ SHorizontalBox::Slot().AutoWidth().Padding(8, 0)
			[
				SNew(SButton).ContentPadding(FMargin(16, 6)).Text(LOCTEXT("Back", "Back")).Visibility_Lambda([] { return ShowIf(Setup()->GetState() == EMangoMotionSetupState::Ready); }).OnClicked_Lambda([this] { OnBack.ExecuteIfBound(); return FReply::Handled(); })
			]
		];
}
#undef LOCTEXT_NAMESPACE
