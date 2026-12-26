import type { Privilege } from "@/api";
import { ErrorText } from "@/ui/Feedback";
import { type Bound, CheckField } from "@/ui/Field";
import { FormGroup } from "@/ui/Form";
import styles from "./PrivilegeFields.module.css";

export interface PrivilegeGroup {
  title: string;
  choices: readonly { code: Privilege; label: string }[];
}

/** Privileges to choose from, in groups. */
export function PrivilegeFields({
  value,
  onChange,
  error,
  groups,
}: Bound<Privilege[]> & { groups: readonly PrivilegeGroup[] }) {
  const toggle = (code: Privilege, on: boolean) =>
    onChange(on ? [...value, code] : value.filter((one) => one !== code));
  return (
    <>
      <div className={styles.areas}>
        {groups.map(({ title, choices }) => (
          <FormGroup key={title} title={title}>
            {choices.map((one) => (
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
