// Copyright 2026 Leon Boussen. All Rights Reserved.
#pragma once

#include "CoreMinimal.h"
#include "UObject/SoftObjectPath.h"

/** Something in the open project that keeps the chosen characters from working. */
struct FMangoMotionIssue
{
	FName Id;
	FText Title, Meaning;
	/** Empty when only the user can solve it. */
	FText Fix;
};

/** Looks only at what the chosen characters need, and changes the project only through Fix. */
struct FMangoMotionProjectCheck
{
	static TArray<FMangoMotionIssue> Find(const FSoftObjectPath& Body, const FSoftObjectPath& Face);
	/** Everything it changes needs a restart of the editor. */
	static bool Fix(FName Id, FString& OutError);
	static void Hide(FName Id);
	static bool NeedsRestart();
};
