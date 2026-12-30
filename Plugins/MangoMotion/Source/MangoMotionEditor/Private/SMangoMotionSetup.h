// Copyright 2026 Leon Boussen. All Rights Reserved.
#pragma once

#include "Widgets/SCompoundWidget.h"

class UMangoMotionSetupSubsystem;

/** Installs the tracker: says what will be downloaded, asks where to put it, and shows the progress. */
class SMangoMotionSetup : public SCompoundWidget
{
public:
	SLATE_BEGIN_ARGS(SMangoMotionSetup) {}
		/** Back to the panel; only offered when the tracker works. */
		SLATE_EVENT(FSimpleDelegate, OnBack)
	SLATE_END_ARGS()
	void Construct(const FArguments& Args);
	/** Fill in the folder again, after the setup or the settings changed. */
	void Reset();

private:
	TSharedRef<SWidget> BuildChoices();
	TSharedRef<SWidget> BuildProgress();
	FText Intro() const;
	void CheckFolder();
	void Browse();
	void BrowsePython();
	static UMangoMotionSetupSubsystem* Setup();
	static bool IsRunning();

	FSimpleDelegate OnBack;
	FString Folder, FolderProblem, FolderNote, OwnPython;
	bool bGpu = false, bHasGpu = false, bFixed = false;
};
