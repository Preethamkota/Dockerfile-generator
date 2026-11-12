import { useCallback, useEffect, useState } from "react";

import Footer from "./components/Footer.jsx";
import NavBar from "./components/NavBar.jsx";
import { useHashRoute } from "./hooks/useHashRoute.js";
import { useProjects } from "./hooks/useProjects.js";
import HomePage from "./pages/HomePage.jsx";
import ProjectPage from "./pages/ProjectPage.jsx";

export default function App() {
  const [route, navigate] = useHashRoute();
  const { projects, error, reload } = useProjects();
  const [pendingSection, setPendingSection] = useState(null);

  const openProject = useCallback((id) => navigate(`/projects/${id}`), [navigate]);

  const onCreated = useCallback(
    (id) => {
      reload();
      openProject(id);
    },
    [reload, openProject],
  );

  // Section links work from any page: go home first, then scroll.
  const goToSection = useCallback(
    (section) => {
      if (route.name !== "home") navigate("/");
      setPendingSection(section);
    },
    [route.name, navigate],
  );

  useEffect(() => {
    if (!pendingSection || route.name !== "home") return;

    const frame = requestAnimationFrame(() => {
      document.getElementById(pendingSection)?.scrollIntoView({ behavior: "smooth" });
      setPendingSection(null);
    });

    return () => cancelAnimationFrame(frame);
  }, [pendingSection, route.name]);

  return (
    <>
      <a className="visually-hidden" href="#main">
        Skip to content
      </a>
      <NavBar onSection={goToSection} />
      <main id="main">
        {route.name === "project" ? (
          <ProjectPage key={route.id} id={route.id} />
        ) : (
          <HomePage
            projects={projects}
            projectsError={error}
            onCreated={onCreated}
            onOpen={openProject}
            onSection={goToSection}
          />
        )}
      </main>
      <Footer />
    </>
  );
}
