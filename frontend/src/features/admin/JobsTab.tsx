import { useMutation, useSuspenseQuery } from "@tanstack/react-query";
import { Play } from "lucide-react";
import { api, type JobInfo, read } from "@/api";
import { IconButton } from "@/ui/Button";
import { ErrorText, Muted } from "@/ui/Feedback";
import { notify } from "@/ui/Notices";
import { Banner, Section } from "@/ui/Page";
import { Status } from "@/ui/Status";
import { type Column, Table } from "@/ui/Table";
import { Moment } from "@/ui/Time";
import { whenOf } from "./cron";
import { adminQueries } from "./queries";

/** What PartStudio does by itself, and how it went last. */
export function JobsTab() {
  const { data } = useSuspenseQuery({ ...adminQueries.jobs(), refetchInterval: 10_000 });
  return (
    <Section title="Jobs" note="The worker does these by itself.">
      <JobsTable jobs={data.jobs} running={data.worker_running} />
    </Section>
  );
}

export function JobsTable({ jobs, running }: { jobs: JobInfo[]; running: boolean }) {
  const { mutate, error } = useMutation({
    mutationFn: ({ name }: JobInfo) =>
      read(api.POST("/api/v1/jobs/{name}/run", { params: { path: { name } } })),
    onSuccess: ({ requested }, { title }) =>
      notify(
        requested
          ? `“${title}” starts in a few seconds.`
          : `“${title}” is waiting to start already.`,
      ),
  });
  const columns: Column<JobInfo>[] = [
    { key: "title", header: "Job", main: true, cell: (job) => job.title },
    { key: "when", header: "When", tight: true, cell: (job) => whenOf(job.cron) },
    {
      key: "last",
      header: "Last run",
      tight: true,
      cell: ({ last }) => (last ? <Moment at={last.finished_at} /> : <Muted>Never</Muted>),
    },
    {
      key: "result",
      header: "Result",
      cell: ({ last }) =>
        last && <Status tone={last.failed ? "bad" : "good"}>{last.message || "Done"}</Status>,
    },
    {
      key: "actions",
      header: "Actions",
      actions: true,
      cell: (job) => (
        <IconButton
          icon={Play}
          label={`Run “${job.title}” now`}
          hint="Run now"
          onClick={() => mutate(job)}
        />
      ),
    },
  ];
  return (
    <>
      {!running && (
        <Banner>
          <Status tone="bad">No worker is running.</Status>
          <p>None of these jobs happen until the service “worker” is started.</p>
        </Banner>
      )}
      <ErrorText error={error} />
      <Table label="Jobs" columns={columns} rows={jobs} rowKey={(job) => job.name} />
    </>
  );
}
