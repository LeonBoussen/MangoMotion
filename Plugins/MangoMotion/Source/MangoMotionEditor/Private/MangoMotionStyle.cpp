// Copyright 2026 Leon Boussen. All Rights Reserved.
#include "MangoMotionStyle.h"
#include "Brushes/SlateImageBrush.h"
#include "Interfaces/IPluginManager.h"
#include "Misc/Paths.h"
#include "Styling/AppStyle.h"
#include "Styling/SlateStyle.h"
#include "Styling/SlateStyleRegistry.h"

namespace
{
	TSharedPtr<FSlateStyleSet> MangoStyle;
}

void FMangoMotionStyle::Register()
{
	const TSharedPtr<IPlugin> Plugin = IPluginManager::Get().FindPlugin(TEXT("MangoMotion"));
	const FString Dir = Plugin ? Plugin->GetBaseDir() / TEXT("Resources") : FString();
	const bool bSvg = FPaths::FileExists(Dir / TEXT("Icon.svg"));
	if (!bSvg && !FPaths::FileExists(Dir / TEXT("Icon128.png"))) { return; }
	MangoStyle = MakeShared<FSlateStyleSet>(TEXT("MangoMotionStyle"));
	for (const auto& [Name, Size] : { MakeTuple(TEXT("MangoMotion.Icon"), 20.f), MakeTuple(TEXT("MangoMotion.Icon.Small"), 16.f) })
	{
		if (bSvg) { MangoStyle->Set(Name, new FSlateVectorImageBrush(Dir / TEXT("Icon.svg"), FVector2f(Size, Size))); }
		else { MangoStyle->Set(Name, new FSlateImageBrush(Dir / TEXT("Icon128.png"), FVector2f(Size, Size))); }
	}
	FSlateStyleRegistry::RegisterSlateStyle(*MangoStyle);
}

void FMangoMotionStyle::Unregister()
{
	if (MangoStyle) { FSlateStyleRegistry::UnRegisterSlateStyle(*MangoStyle); MangoStyle.Reset(); }
}

FSlateIcon FMangoMotionStyle::Icon()
{
	return MangoStyle ? FSlateIcon(MangoStyle->GetStyleSetName(), "MangoMotion.Icon", "MangoMotion.Icon.Small") : FSlateIcon(FAppStyle::GetAppStyleSetName(), "ClassIcon.AnimSequence");
}
