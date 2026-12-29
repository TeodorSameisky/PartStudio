import { useMutation, useSuspenseQuery } from "@tanstack/react-query";
import { Pencil, RefreshCw } from "lucide-react";
import {
  api,
  type Currency,
  type CurrencyRate,
  type ExchangeRates,
  type PriceProvider,
  queryClient,
  read,
} from "@/api";
import { Sub } from "@/features/shared/Names";
import { count, formatDay, formatMonth, formatNumber, listed } from "@/format";
import { currencies } from "@/labels";
import { Bars } from "@/ui/Bars";
import { Actions, Button, IconButton } from "@/ui/Button";
import { Dialog } from "@/ui/Dialog";
import { ErrorText, Muted } from "@/ui/Feedback";
import { CheckField, optionsOf, SelectField, TextField } from "@/ui/Field";
import { Form, FormError, useForm } from "@/ui/Form";
import { notify } from "@/ui/Notices";
import { Fact, Facts, Section } from "@/ui/Page";
import { Status } from "@/ui/Status";
import { type Column, Table } from "@/ui/Table";
import { Day } from "@/ui/Time";
import { adminQueries } from "./queries";

interface Shown {
  provider: PriceProvider;
}

const providerColumns: Column<PriceProvider>[] = [
  { key: "name", header: "Provider", main: true, cell: (one) => one.name },
  {
    key: "hours",
    header: "Keep prices for",
    cell: (one) => (one.cache_hours > 0 ? count(one.cache_hours, "hour") : "Not kept"),
  },
  {
    key: "used",
    header: "Used",
    cell: ({ used, quota, counted, period }) => (
      <>
        {formatNumber(used)}
        {quota && ` of ${formatNumber(quota)}`}
        <Sub>
          {counted} {period === "day" ? "today" : "this month"}
        </Sub>
      </>
    ),
  },
  {
    key: "history",
    header: "History",
    cell: (one) => one.history.some(({ used }) => used > 0) && <History provider={one} />,
  },
  { key: "status", header: "Status", cell: (one) => <ProviderStatus provider={one} /> },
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

function ProviderStatus({ provider: { has_keys, enabled, used_up } }: Shown) {
  if (!has_keys) return <Status tone="none">Access key missing</Status>;
  if (!enabled) return <Status tone="none">Turned off</Status>;
  if (used_up) return <Status tone="wait">Quota used up</Status>;
  return <Status tone="good">In use</Status>;
}

/** The last days or months at a glance, and all of their numbers behind it. */
function History({ provider: { name, quota, counted, period, history } }: Shown) {
  const format = period === "day" ? formatDay : formatMonth;
  const title = `Usage of ${name}`;
  const last = `last ${count(history.length, period)}`;
  return (
    <>
      <Dialog
        trigger={
          <Bars
            label={`${title} in the ${last}`}
            bars={history.map(({ begins, used }) => ({
              key: begins,
              value: used,
              text: `${format(begins)}: ${formatNumber(used)} used`,
            }))}
            limit={quota}
          />
        }
        title={title}
        text={
          quota
            ? `The quota is ${formatNumber(quota)} ${counted} per ${period}.`
            : `There is no quota. The numbers are ${counted} per ${period}.`
        }
      >
        <Facts>
          {history.toReversed().map(({ begins, used }) => (
            <Fact key={begins} name={format(begins)}>
              {formatNumber(used)}
            </Fact>
          ))}
        </Facts>
      </Dialog>
      <Sub>{last}</Sub>
    </>
  );
}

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

/** Nonsense becomes a number that the server refuses with the right words. */
function wholeNumber(text: string): number {
  const digits = text.replace(/[\s,]/g, "");
  return /^\d+$/.test(digits) ? Number(digits) : 0.5;
}

function ProviderForm({ provider, close }: Shown & { close: () => void }) {
  const { code, name, portal, note, counted, period } = provider;
  const form = useForm({
    initial: {
      enabled: provider.enabled,
      cache_hours: String(provider.cache_hours),
      quota: String(provider.quota ?? ""),
    },
    send: ({ enabled, cache_hours, quota }) =>
      read(
        api.PUT("/api/v1/price-providers/{code}", {
          params: { path: { code } },
          body: {
            enabled,
            cache_hours: wholeNumber(cache_hours),
            quota: quota.trim() ? wholeNumber(quota) : null,
          },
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
        hint="0 keeps nothing. Costs of BOMs only use prices that are kept."
        numeric
        short
      />
      <TextField
        {...form.field("quota")}
        label={`Quota of ${counted} per ${period}`}
        hint={`When it is used up, this provider is not asked again until the next ${period}. Leave it empty for no quota. ${note}`}
        numeric
        short
        optional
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

function CheckConnection({ provider: { code, name } }: Shown) {
  const { mutate, isPending, isSuccess, error } = useMutation({
    mutationFn: () =>
      read(api.POST("/api/v1/price-providers/{code}/check", { params: { path: { code } } })),
    // A question without an answer is counted too.
    onError: () => queryClient.invalidateQueries(adminQueries.providers()),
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
