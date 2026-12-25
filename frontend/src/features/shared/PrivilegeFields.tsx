import { useSuspenseQuery } from "@tanstack/react-query";
import type { Privilege } from "@/api";
import { ErrorText } from "@/ui/Feedback";
import { type Bound, CheckField } from "@/ui/Field";
import { FormGroup } from "@/ui/Form";
import styles from "./PrivilegeFields.module.css";
import { privilegesQuery } from "./queries";

/** Privileges to choose from, grouped by what they are about. */
export function PrivilegeFields({
  value,
  onChange,
  error,
  possible,
}: Bound<Privilege[]> & {
  /** Only these. Without it, all that exist. */
  possible?: readonly Privilege[];
}) {
  const { data } = useSuspenseQuery(privilegesQuery);
  const shown = possible ? data.filter((one) => possible.includes(one.code)) : data;
  const toggle = (code: Privilege, on: boolean) =>
    onChange(on ? [...value, code] : value.filter((one) => one !== code));
  return (
    <>
      <div className={styles.areas}>
        {[...Map.groupBy(shown, (one) => one.area)].map(([area, list]) => (
          <FormGroup key={area} title={area}>
            {list.map((one) => (
              <CheckField
                key={one.code}
                name={one.code}
                label={one.label}
                value={value.includes(one.code)}
                onChange={(on) => toggle(one.code, on)}
              />
            ))}
          </FormGroup>
        ))}
      </div>
      {error && <ErrorText error={new Error(error)} />}
    </>
  );
}
