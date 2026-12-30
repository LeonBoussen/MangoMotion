// Copyright 2026 Leon Boussen. All Rights Reserved.
#pragma once

#include "CoreMinimal.h"
#include "Dom/JsonObject.h"
#include "HAL/PlatformProcess.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

DECLARE_LOG_CATEGORY_EXTERN(LogMangoMotionTracker, Log, All);

/** A child process: `python -m mangomotion ...`, or the setup. Its output is read line by line, and it dies with the editor even when the editor crashes. */
class FMangoMotionProcess
{
public:
	~FMangoMotionProcess() { Kill(); }
	/** Args are everything after "mangomotion". */
	bool Start(const FString& Args, FString& OutError);
	bool Run(const FString& Program, const FString& Args, const FString& Dir, FString& OutError);
	bool IsValid() const { return Handle.IsValid(); }
	/** Hands over complete output lines. Returns false once the process has ended; OutCode is its exit code. */
	bool Pump(TFunctionRef<void(const FString&)> OnLine, int32& OutCode);
	void Kill();
	/** Writes the last plain-text output (Python errors) to the log. */
	void LogTail() const;

	/** Values end up inside a quoted command line argument. */
	static bool IsSafeArg(const FString& S) { return !S.IsEmpty() && !S.Contains(TEXT("\"")) && !S.EndsWith(TEXT("\\")) && !S.StartsWith(TEXT("-")) && !S.Contains(TEXT("\n")); }
	static FString NewStopFile();

private:
	void Close();
	mutable FProcHandle Handle;
	void* ReadPipe = nullptr;
	void* WritePipe = nullptr;
	/** Holds the process and everything that it starts. */
	void* Job = nullptr;
	TArray<uint8> Buffer;
	TArray<FString> Tail;
};

/** Null when the text is not a JSON object. */
inline TSharedPtr<FJsonObject> ParseObject(const FString& Json)
{
	TSharedPtr<FJsonObject> Obj;
	return FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json), Obj) ? Obj : nullptr;
}
