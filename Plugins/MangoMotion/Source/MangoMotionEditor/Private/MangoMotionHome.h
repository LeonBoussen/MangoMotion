// Copyright 2026 Leon Boussen. All Rights Reserved.
#pragma once

#include "CoreMinimal.h"

enum class EMangoMotionSetupState : uint8;

/** Where the tracker (Python, its packages and the models) is installed, and whether it fits this version of the plugin. One installation serves every project. */
struct FMangoMotionHome
{
	enum class EFrom : uint8 { Nowhere, Environment, Setting, InstallFile };
	FString Dir;
	EFrom From = EFrom::Nowhere;

	static FMangoMotionHome Find();
	/** The same without looking around: environment variable first, then the project setting, then install.json. */
	static FMangoMotionHome Find(const FString& Environment, const FString& Setting, const FString& InstallJson);
	/** Setup cannot choose another folder than the one that the environment or the project prescribes. */
	bool IsFixed() const { return From == EFrom::Environment || From == EFrom::Setting; }
	FString Python() const { return Dir / TEXT("venv/Scripts/python.exe"); }
	EMangoMotionSetupState Check(bool& bOutGpu) const;
	/** Does ready.json belong to one of these lock files? */
	static bool Fits(const FString& ReadyJson, const FString& LockHash, const FString& GpuLockHash, bool& bOutGpu);

	/** The tracker's code inside the plugin. Read only. */
	static FString TrackerDir();
	static FString SetupScript() { return TrackerDir() / TEXT("setup.ps1"); }
	/** Lower case hex, empty when the file cannot be read. */
	static FString Sha256(const FString& File);

	/** D:/MangoMotion on the drive with the most free space. */
	static FString Suggest();
	/** A folder with other things in it gets a subfolder of its own. */
	static FString Tidy(const FString& Picked);
	/** Why this text cannot be the folder, or empty. Does not look at the disk. */
	static FString WhyNotPath(const FString& Path);
	/** As WhyNotPath, and also looks at the disk. */
	static FString WhyNot(const FString& Path, bool bGpu);
	/** Free bytes on the drive of this path; 0 when there is no such drive. */
	static uint64 FreeSpace(const FString& Path);
};

/** One line that setup.ps1 -Json prints. */
struct FMangoMotionSetupEvent
{
	enum class EKind : uint8 { Step, Progress, Done, Error };
	EKind Kind = EKind::Step;
	int32 Index = 0, Count = 0;
	float Value = 0.f;
	FString Message, Fix, Home;
	static bool Parse(const FString& Line, FMangoMotionSetupEvent& Out);
};
