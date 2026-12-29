#include "Modules/ModuleManager.h"
#include "SVidMocapPanel.h"
#include "Framework/Docking/TabManager.h"
#include "Styling/AppStyle.h"
#include "Widgets/Docking/SDockTab.h"
#include "WorkspaceMenuStructure.h"
#include "WorkspaceMenuStructureModule.h"

#define LOCTEXT_NAMESPACE "VidMocapEditor"

class FVidMocapEditorModule : public IModuleInterface
{
	const FName TabId = TEXT("VidMocap");
	virtual void StartupModule() override
	{
		if (!FSlateApplication::IsInitialized()) { return; }
		FGlobalTabmanager::Get()->RegisterNomadTabSpawner(TabId, FOnSpawnTab::CreateLambda([](const FSpawnTabArgs&) { return SNew(SDockTab).TabRole(NomadTab)[SNew(SVidMocapPanel)]; }))
			.SetDisplayName(LOCTEXT("Tab", "VidMocap"))
			.SetTooltipText(LOCTEXT("TabTip", "Video or webcam to body and face animation"))
			.SetGroup(WorkspaceMenu::GetMenuStructure().GetLevelEditorCategory())
			.SetIcon(FSlateIcon(FAppStyle::GetAppStyleSetName(), "ClassIcon.AnimSequence"));
	}
	virtual void ShutdownModule() override { if (FSlateApplication::IsInitialized()) { FGlobalTabmanager::Get()->UnregisterNomadTabSpawner(TabId); } }
};
IMPLEMENT_MODULE(FVidMocapEditorModule, VidMocapEditor)
#undef LOCTEXT_NAMESPACE
