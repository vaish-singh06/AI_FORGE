import { useReadiness, useVersion } from "@/api/health";

export function HealthStatus() {
  const ready = useReadiness();
  const version = useVersion();

  let label = "checking…";
  let tone = "text-neutral-500";
  if (ready.isSuccess) {
    label = "healthy";
    tone = "text-green-700";
  } else if (ready.isError) {
    label = "unavailable";
    tone = "text-red-700";
  }

  return (
    <section aria-labelledby="status-heading" className="rounded-lg border border-neutral-200 p-4">
      <h2 id="status-heading" className="text-lg font-semibold">
        System status
      </h2>
      <p role="status" className="mt-2">
        Backend: <strong className={tone}>{label}</strong>
      </p>
      {version.data && (
        <p className="mt-1 text-sm text-neutral-600">
          Version {version.data.version} ({version.data.git_sha})
        </p>
      )}
    </section>
  );
}
