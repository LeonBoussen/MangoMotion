// Copyright 2026 Leon Boussen. All Rights Reserved.
#include "Modules/ModuleManager.h"
#include "MangoMotionStyle.h"
#include "SMangoMotionPanel.h"
#include "Framework/Docking/TabManager.h"
#include "ToolMenus.h"
#include "Widgets/Docking/SDockTab.h"
#include "WorkspaceMenuStructure.h"
#include "WorkspaceMenuStructureModule.h"

#define LOCTEXT_NAMESPACE "MangoMotionEditor"

class FMangoMotionEditorModule : public IModuleInterface
{
	const FName TabId = TEXT("MangoMotion");
	virtual void StartupModule() override
	{
		if (!FSlateApplication::IsInitialized()) { return; }
		FMangoMotionStyle::Register();
		FGlobalTabmanager::Get()->RegisterNomadTabSpawner(TabId, FOnSpawnTab::CreateLambda([](const FSpawnTabArgs&) { return SNew(SDockTab).TabRole(NomadTab)[SNew(SMangoMotionPanel)]; }))
			.SetDisplayName(LOCTEXT("Tab", "Mango Motion"))
			.SetTooltipText(LOCTEXT("TabTip", "Video or webcam to body and face animation"))
			.SetGroup(WorkspaceMenu::GetMenuStructure().GetLevelEditorCategory())
			.SetIcon(FMangoMotionStyle::Icon());
		UToolMenus::RegisterStartupCallback(FSimpleMulticastDelegate::FDelegate::CreateRaw(this, &FMangoMotionEditorModule::AddButton));
	}
	void AddButton()
	{
		FToolMenuOwnerScoped Owner(this);
		UToolMenus::Get()->ExtendMenu("LevelEditor.LevelEditorToolBar.User")->FindOrAddSection("MangoMotion").AddEntry(FToolMenuEntry::InitToolBarButton(TabId,
			FUIAction(FExecuteAction::CreateLambda([Id = TabId] { FGlobalTabmanager::Get()->TryInvokeTab(Id); })),
			LOCTEXT("Button", "Mango Motion"), LOCTEXT("ButtonTip", "Open Mango Motion: video or webcam to body and face animation"), FMangoMotionStyle::Icon()));
	}
	virtual void ShutdownModule() override
	{
		UToolMenus::UnRegisterStartupCallback(this);
		UToolMenus::UnregisterOwner(this);
		if (FSlateApplication::IsInitialized()) { FGlobalTabmanager::Get()->UnregisterNomadTabSpawner(TabId); }
		FMangoMotionStyle::Unregister();
	}
};
IMPLEMENT_MODULE(FMangoMotionEditorModule, MangoMotionEditor)
#undef LOCTEXT_NAMESPACE
