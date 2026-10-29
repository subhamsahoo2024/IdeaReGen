import { AnimatePresence, motion } from "framer-motion";
import { WorkspaceProvider, useWorkspace } from "./context/WorkspaceContext";
import { ToastProvider } from "./components/ui/Toast";
import HomeView from "./views/HomeView";
import WorkspaceView from "./views/WorkspaceView";

/*
 * ═══════════════════════════════════════════════════════════════════════════
 * MANUAL TESTING CHECKLIST (App-level)
 * ═══════════════════════════════════════════════════════════════════════════
 *
 * 1. HOME SCREEN LOADS FIRST
 *    - On launch: HomeView is shown (header with "IdeaReGen - Ideate, Research, Generate").
 *    - "New Project" button (#create-project-btn) opens the create modal.
 *    - Filling only the title and clicking "Create Project" immediately
 *      navigates into the WorkspaceView for that project.
 *    - Projects can ONLY be created from the Home screen.
 *
 * 2. PROJECT SEARCH
 *    - Type in #project-search-input → project grid filters live by title/description.
 *    - Empty search result shows "No projects match" empty state.
 *    - Clear search → all projects reappear.
 *
 * 3. PROJECT NAVIGATION
 *    - Clicking any project card navigates to WorkspaceView with a smooth fade.
 *    - "← Back to Projects" (#back-to-projects-btn) in LeftPanel returns to HomeView.
 *    - The selected project's title is shown in LeftPanel's header.
 *
 * 4. DELETE PROJECT
 *    - Hover a project card → Delete button appears.
 *    - First click → button shows "Confirm?".
 *    - Second click → project removed, card exits with animation, toast shown.
 * ═══════════════════════════════════════════════════════════════════════════
 */

function AppRouter() {
  const { currentView } = useWorkspace();

  return (
    <AnimatePresence mode="wait">
      {currentView === "home" ? (
        <motion.div
          key="home"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.18 }}
          className="w-full h-full overflow-hidden"
        >
          <HomeView />
        </motion.div>
      ) : (
        <motion.div
          key="workspace"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.18 }}
          className="w-full h-full overflow-hidden"
        >
          <WorkspaceView />
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export default function App() {
  return (
    <WorkspaceProvider>
      <ToastProvider />
      <AppRouter />
    </WorkspaceProvider>
  );
}
