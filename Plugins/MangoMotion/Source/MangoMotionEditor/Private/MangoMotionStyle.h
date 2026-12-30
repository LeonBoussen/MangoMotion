// Copyright 2026 Leon Boussen. All Rights Reserved.
#pragma once

#include "Textures/SlateIcon.h"

/** The mango in menus, the toolbar and on the tab. Falls back to an icon of Unreal when the picture is missing. */
struct FMangoMotionStyle
{
	static void Register();
	static void Unregister();
	static FSlateIcon Icon();
};
