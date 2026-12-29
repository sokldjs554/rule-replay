import { useState, type ComponentProps } from "react";
import { projectFetch, projectName } from "./project";

// Native links cannot send the project's bearer header. Never put it in the URL.
export function ProjectLink({
  href,
  ...props
}: ComponentProps<"a"> & { href: string }) {
  const [failed, setFailed] = useState(false);
  if (!projectName()) return <a href={href} {...props} />;
  async function download() {
    setFailed(false);
    try {
      const response = await projectFetch(href);
      const blob = await response.blob();
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = props.download || "rule-replay-evidence.json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    } catch {
      setFailed(true);
    }
  }
  return (
    <>
      <a
        {...props}
        href={href}
        onClick={(event) => {
          event.preventDefault();
          void download();
        }}
      />
      {failed && (
        <span role="alert">이 프로젝트의 파일을 받지 못했습니다.</span>
      )}
    </>
  );
}
