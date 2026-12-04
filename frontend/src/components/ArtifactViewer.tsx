import { useArtifact } from "@/api/runs";
import { artifactLabel } from "@/lib/stages";

/** Shows artifact JSON as text. React escapes it; nothing is rendered as HTML. */
export function ArtifactViewer({ runId, kind }: { runId: string; kind: string }) {
  const artifact = useArtifact(runId, kind);
  if (artifact.isPending) return <p role="status">Loading artifact…</p>;
  if (artifact.isError) return <p role="alert">Could not load the artifact.</p>;
  return (
    <section aria-labelledby="artifact-heading" className="mt-4">
      <h3 id="artifact-heading" className="font-semibold">
        {artifactLabel(kind)} — version {artifact.data.version} (schema{" "}
        {artifact.data.schema_version})
      </h3>
      <pre className="mt-2 max-h-96 overflow-auto rounded bg-neutral-100 p-3 text-xs">
        {JSON.stringify(artifact.data.content, null, 2)}
      </pre>
    </section>
  );
}
