// Copyright 2026 Leon Boussen. All Rights Reserved.
#pragma once

#include "EditorSubsystem.h"
#include "Containers/Ticker.h"
#include "MangoMotionSetup.generated.h"

UENUM(BlueprintType)
enum class EMangoMotionSetupState : uint8 { Ready, Missing, Outdated, Running };

DECLARE_MULTICAST_DELEGATE(FOnMangoMotionSetupReady);

/** Knows whether the tracker is installed on this PC, and installs it when the user asks for that in the panel. */
UCLASS()
class MANGOMOTIONEDITOR_API UMangoMotionSetupSubsystem : public UEditorSubsystem
{
	GENERATED_BODY()
public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
	virtual void Deinitialize() override;

	UFUNCTION(BlueprintPure, Category="Mango Motion|Setup") EMangoMotionSetupState GetState() const;
	/** Look again, for example after another project did the setup. */
	UFUNCTION(BlueprintCallable, Category="Mango Motion|Setup") void Refresh();
	/** Folder of the installation; empty when there is none. */
	UFUNCTION(BlueprintPure, Category="Mango Motion|Setup") FString GetHome() const { return Home; }
	UFUNCTION(BlueprintPure, Category="Mango Motion|Setup") bool HasGpuModel() const { return bGpu; }
	UFUNCTION(BlueprintPure, Category="Mango Motion|Setup") float GetProgress() const { return Progress; }
	/** What setup is doing now, such as "Step 2 of 5: Packages". */
	UFUNCTION(BlueprintPure, Category="Mango Motion|Setup") FString GetStep() const { return Step; }
	/** What went wrong in the last setup, and what to do about it. Empty when nothing did. */
	UFUNCTION(BlueprintPure, Category="Mango Motion|Setup") FString GetError() const { return Error; }
	UFUNCTION(BlueprintPure, Category="Mango Motion|Setup") FString GetFix() const { return Fix; }

	/** Downloads. Not for scripts: only the button in the panel calls this. OwnPython is empty, or a python.exe to use instead of downloading one. */
	bool StartSetup(const FString& Dir, bool bWithGpu, const FString& OwnPython);
	/** What was downloaded stays, a next setup continues with it. */
	void CancelSetup();
	bool WasCancelled() const { return bCancelled; }
	FOnMangoMotionSetupReady OnReady;

private:
	bool Tick(float);
	void HandleLine(const FString& Line);
	bool Fail(const FString& What, const FString& ToDo);

	TSharedPtr<class FMangoMotionProcess> Process;
	FTSTicker::FDelegateHandle Ticker;
	EMangoMotionSetupState State = EMangoMotionSetupState::Missing;
	FString Home, Step, Error, Fix;
	float Progress = 0.f;
	bool bGpu = false, bDone = false, bCancelled = false;
};
