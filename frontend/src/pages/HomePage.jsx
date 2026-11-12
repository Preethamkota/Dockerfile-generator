import Hero from "../components/Hero.jsx";
import HowItWorks from "../components/HowItWorks.jsx";
import ProjectsSection from "../components/ProjectsSection.jsx";

export default function HomePage({ projects, projectsError, onCreated, onOpen, onSection }) {
  return (
    <>
      <Hero projects={projects} onCreated={onCreated} onOpen={onOpen} onSection={onSection} />
      <ProjectsSection projects={projects} error={projectsError} onOpen={onOpen} />
      <HowItWorks onStart={() => onSection("generate")} />
    </>
  );
}
