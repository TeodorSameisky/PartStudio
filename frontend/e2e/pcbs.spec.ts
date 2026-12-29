import { readFile } from "node:fs/promises";
import { button, csv, expect, heading, openWindow, row, test, unique } from "./test";

test("a PCB from its first draft to the released BOM", async ({ as }) => {
  const [ada, ben] = [await as("ada"), await as("ben")];
  const name = unique("Sensor board");
  await ada.goto("/pcbs");
  await ada.getByRole("link", { name: "New PCB" }).click();
  await expect(heading(ada, "New PCB")).toBeVisible();
  await ada.getByLabel("Name").fill(name);
  await ada.getByLabel("Repository").fill("https://git.example.com/sensor");
  await button(ada, "Create").click();
  await expect(heading(ada, name)).toBeVisible();
  await expect(ada.getByLabel("Revision")).toHaveValue("A");
  await ada.getByLabel("What is new").fill("First series");
  await button(ada, "Create").click();
  await expect(heading(ada, `${name} revision A`)).toBeVisible();
  await expect(ada.getByText("This revision is a draft. Upload its BOM first.")).toBeVisible();

  // A file with a mistake changes nothing and says where the mistake is.
  await button(ada, "Upload the BOM").click();
  const dialog = ada.getByRole("dialog");
  await dialog
    .getByLabel("BOM")
    .setInputFiles(csv("bad.csv", "KPN,Quantity,References", "1102-001,two,R1 R2"));
  await button(ada, "Upload").click();
  await expect(dialog.getByRole("alert")).toContainText("2");
  await dialog
    .getByLabel("BOM")
    .setInputFiles(
      csv(
        "sensor.csv",
        "KPN,Quantity,References",
        "1102-001,2,R1 R2",
        "1102-900,1,R3",
        "9999-001,1,U1",
      ),
    );
  await button(ada, "Upload").click();
  await expect(dialog).toHaveCount(0);
  await expect(ada.getByText("3 lines from sensor.csv.")).toBeVisible();
  await expect(row(ada, "1102-900")).toContainText("Replaced by 1102-008");
  await ada.getByRole("button", { name: /Unknown number/ }).click();
  await expect(ada).toHaveURL(/problem=unknown_number/);
  await expect(ada.getByRole("table", { name: "BOM" }).getByRole("row")).toHaveCount(2);

  await button(ada, "Replace the BOM").click();
  await dialog
    .getByLabel("BOM")
    .setInputFiles(csv("sensor.csv", "KPN,Quantity,References", "1102-001,2,R1 R2"));
  await button(ada, "Upload").click();
  await expect(dialog).toHaveCount(0);

  await ada.getByRole("link", { name: "Files" }).click();
  await button(ada, "Add a file").click();
  await dialog.getByLabel("File").setInputFiles(csv("sensor-pnp.csv", "R1,1.0,2.0"));
  await dialog.getByLabel("Kind").selectOption("Pick and place");
  await dialog.getByRole("button", { name: "Add" }).click();
  await expect(row(ada, "sensor-pnp.csv")).toBeVisible();

  await ada.getByRole("link", { name: "Review and send" }).click();
  await ada.getByLabel("Send to").selectOption({ label: "Ben Okafor" });
  await button(ada, "Send for approval").click();
  await expect(ada.getByText(/was sent for approval/)).toBeVisible();

  await ben.goto("/reviews");
  await row(ben, `${name} revision A`).getByRole("link").first().click();
  await button(ben, "Release").click();
  await expect(ben.getByText(/was released/)).toBeVisible();

  await ada.goto("/pcbs");
  await ada.getByRole("searchbox").fill(name);
  await row(ada, name).getByRole("link", { name: "A", exact: true }).click();
  await expect(ada.getByText(/Released on .* by Ben Okafor/)).toBeVisible();
  const [download] = await Promise.all([
    ada.waitForEvent("download"),
    button(ada, "BOM with MPNs").click(),
  ]);
  const text = await readFile(await download.path());
  expect(text.byteLength).toBeGreaterThan(100);
  await ada.getByRole("link", { name: "Downloads" }).click();
  await expect(row(ada, "Ada Lindqvist")).toBeVisible();
});

test("a new revision shows what changed since the last one", async ({ as }) => {
  const ada = await as("ada");
  await ada.goto("/pcbs");
  await ada.getByRole("link", { name: "Gate driver" }).click();
  await button(ada, "New revision").click();
  const dialog = ada.getByRole("dialog");
  await expect(dialog.getByLabel("Revision")).toHaveValue("C");
  await button(ada, "Create").click();
  await expect(heading(ada, "Gate driver revision C")).toBeVisible();
  await button(ada, "Upload the BOM").click();
  await dialog
    .getByLabel("BOM")
    .setInputFiles(csv("c.csv", "KPN,Quantity,References", "2101-001,3,U1 U2 U3", "1102-004,1,R1"));
  await button(ada, "Upload").click();
  await expect(dialog).toHaveCount(0);
  await ada.getByRole("link", { name: "Changes" }).click();
  await expect(ada.getByText(/Compared with revision B: 1 added/)).toBeVisible();
  await expect(ada.getByRole("table", { name: "Added" })).toContainText("1102-004");
  await expect(ada.getByRole("table", { name: "Changed" })).toContainText("Added: U3");

  // Discarded again, so that the example stays as the other tests expect it.
  await ada.getByRole("link", { name: "Review and send" }).click();
  await button(ada, "Discard").click();
  await ada.getByLabel("Why is it no longer needed?").fill("Only a test");
  await ada.getByRole("dialog").getByRole("button", { name: "Discard" }).click();
  await expect(openWindow(ada)).toHaveCount(0);
});
