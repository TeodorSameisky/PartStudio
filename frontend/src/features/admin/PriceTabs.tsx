import { useMutation, useSuspenseQuery } from "@tanstack/react-query";
import { Pencil, RefreshCw } from "lucide-react";
import {
  api,
  type Currency,
  type CurrencyRate,
  type ExchangeRates,
  type PriceProvider,
  read,
} from "@/api";
import { count, listed } from "@/format";
import { currencies } from "@/labels";
import { Actions, Button, IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { ErrorText, Muted } from "@/ui/Feedback";
import { CheckField, optionsOf, SelectField, TextField } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { notify } from "@/ui/Notices";
import { Section } from "@/ui/Page";
import { Status } from "@/ui/Status";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { adminQueries } from "./queries";

const providerColumns: Column<PriceProvider>[] = [
  { key: "name", header: "Provider", main: true, cell: (one) => one.name },
  {
    key: "hours",
    header: "Keep prices for",
    cell: (one) => (one.cache_hours > 0 ? count(one.cache_hours, "hour") : "Not kept"),
  },
  {
    key: "status",
    header: "Status",
    cell: (one) =>
      !one.has_keys ? (
        <Status tone="none">Access key missing</Status>
      ) : one.enabled ? (
        <Status tone="good">In use</Status>
      ) : (
        <Status tone="none">Turned off</Status>
      ),
  },
  {
    key: "actions",
    header: "Actions",
    actions: true,
    cell: (one) => (
      <Dialog
        trigger={<IconButton icon={Pencil} label={`Edit ${one.name}`} hint="Edit" />}
        title={one.name}
      >
        {(close) => <ProviderForm provider={one} close={close} />}
      </Dialog>
    ),
  },
];

export function ProvidersTab() {
  const { data: providers } = useSuspenseQuery(adminQueries.providers());
  return (
    <Section
      title="Price providers"
      note="Prices are kept for a limited time and then deleted. They never become part of an MPN."
    >
      <Table
        label="Price providers"
        columns={providerColumns}
        rows={providers}
        rowKey={(one) => one.code}
        empty="There are no providers."
      />
    </Section>
  );
}

function ProviderForm({ provider, close }: { provider: PriceProvider; close: () => void }) {
  const { code, name, portal, note } = provider;
  const form = useForm({
    initial: { enabled: provider.enabled, cache_hours: String(provider.cache_hours) },
    send: ({ enabled, cache_hours }) =>
      read(
        api.PUT("/api/v1/price-providers/{code}", {
          params: { path: { code } },
          // Nonsense becomes a number that the server refuses with the right words.
          body: { enabled, cache_hours: cache_hours.trim() ? Number(cache_hours) : -1 },
        }),
      ),
    done: close,
  });
  return (
    <Form form={form} guard={false}>
      {provider.has_keys ? (
        <CheckConnection provider={provider} />
      ) : (
        <p>
          The access key is missing. Create one at{" "}
          <a href={portal} target="_blank" rel="noreferrer">
            {name}
          </a>
          , then set {listed(provider.keys)} on the server.
        </p>
      )}
      <TextField
        {...form.field("cache_hours")}
        label="Keep prices for how many hours"
        hint={`0 keeps nothing. Costs of BOMs only use prices that are kept. ${note}`}
        numeric
        short
      />
      <CheckField {...form.field("enabled")} label="Ask this provider for prices" />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Save
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </Form>
  );
}

function CheckConnection({ provider: { code, name } }: { provider: PriceProvider }) {
  const { mutate, isPending, isSuccess, error } = useMutation({
    mutationFn: () =>
      read(api.POST("/api/v1/price-providers/{code}/check", { params: { path: { code } } })),
  });
  return (
    <div>
      <Button busy={isPending} onClick={() => mutate()}>
        {isPending ? "Checking…" : "Check the connection"}
      </Button>{" "}
      <span role="status">{isSuccess && <Status tone="good">{name} answers.</Status>}</span>
      <ErrorText error={error} />
    </div>
  );
}

export function CurrencyTab() {
  const { data } = useSuspenseQuery(adminQueries.rates());
  return (
    <>
      <Section
        title="Default currency"
        note="All costs are shown in it, and new offers start with it. Existing offers keep theirs."
        tools={
          <Dialog
            trigger={<IconButton icon={Pencil} label="Change the default currency" />}
            title="Default currency"
          >
            {(close) => <CurrencyForm currency={data.base as Currency} close={close} />}
          </Dialog>
        }
      >
        <p>{data.base}</p>
      </Section>
      <Rates data={data} />
    </>
  );
}

function CurrencyForm({ currency, close }: { currency: Currency; close: () => void }) {
  const form = useForm({
    initial: { currency },
    send: (body) => read(api.PUT("/api/v1/default-currency", { body })),
    done: ({ base }) => {
      notify(`Costs are now shown in ${base}.`);
      close();
    },
  });
  return (
    <Form form={form} guard={false}>
      <SelectField
        {...form.field("currency")}
        label="Show all costs in"
        options={optionsOf(currencies)}
        short
      />
      <FormError form={form} />
      <Actions>
        <Button type="submit" look="main" busy={form.busy}>
          Save
        </Button>
        <Button onClick={close}>Cancel</Button>
      </Actions>
    </Form>
  );
}

function Rates({ data }: { data: ExchangeRates }) {
  const { mutate, isPending, error } = useMutation({
    mutationFn: () => read(api.POST("/api/v1/exchange-rates/refresh")),
    onSuccess: () => notify("The exchange rates are up to date."),
  });
  const columns: Column<CurrencyRate>[] = [
    { key: "currency", header: "Currency", main: true, cell: (one) => one.currency },
    {
      key: "rate",
      header: `1 ${data.base} is`,
      cell: (one) => one.rate ?? <Muted>No rate</Muted>,
    },
    {
      key: "day",
      header: "Rate of",
      cell: (one) =>
        one.published_on && (
          <>
            <Day at={one.published_on} />
            {one.old && (
              <>
                {" "}
                <Status tone="wait">Out of date</Status>
              </>
            )}
          </>
        ),
    },
  ];
  return (
    <Section
      title="Exchange rates"
      note={
        <>
          They come from the European Central Bank through{" "}
          <a href="https://frankfurter.dev/" target="_blank" rel="noreferrer">
            Frankfurter
          </a>{" "}
          and are updated by themselves. Prices in a currency without a rate are left out.
        </>
      }
      tools={
        data.turned_on && (
          <IconButton
            icon={RefreshCw}
            label="Get the current rates"
            disabled={isPending}
            onClick={() => mutate()}
          />
        )
      }
    >
      <ErrorText error={error} />
      {!data.turned_on && <p>Exchange rates are turned off on this server.</p>}
      <Table
        label="Exchange rates"
        columns={columns}
        rows={data.rates}
        rowKey={(one) => one.currency}
      />
    </Section>
  );
}
