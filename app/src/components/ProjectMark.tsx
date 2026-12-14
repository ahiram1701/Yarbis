import { Folder } from "lucide-react";
import type { ProjectInfo } from "../api/types";

/** Marca de un proyecto: su emoji, o una carpeta de su color (o del acento). */
export function ProjectMark({ project, className = "size-4" }: { project: Pick<ProjectInfo, "emoji" | "color">; className?: string }) {
  if (project.emoji) {
    return (
      <span aria-hidden className={`grid shrink-0 place-items-center leading-none ${className}`}>
        {project.emoji}
      </span>
    );
  }
  return <Folder aria-hidden className={`shrink-0 ${project.color ? "" : "text-accent"} ${className}`} style={project.color ? { color: project.color } : undefined} />;
}
