import { useCallback, useEffect, useState } from "react";

// Routes: "#/" (home) and "#/projects/<id>".
function parse(hash) {
  const match = hash.match(/^#\/projects\/([0-9a-f]{32})$/);
  return match ? { name: "project", id: match[1] } : { name: "home" };
}

export function useHashRoute() {
  const [route, setRoute] = useState(() => parse(window.location.hash));

  useEffect(() => {
    const onChange = () => {
      setRoute(parse(window.location.hash));
      window.scrollTo({ top: 0 });
    };
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  const navigate = useCallback((path) => {
    window.location.hash = path;
  }, []);

  return [route, navigate];
}
