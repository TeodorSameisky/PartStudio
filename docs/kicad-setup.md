# Setting up KiCad

This is how the approved parts of PartStudio get into KiCad on your computer. You need KiCad 11 or newer, and an
account in PartStudio that may use the library. If your account has no tab *KiCad*, ask an administrator.

There are two ways, and you can use both:

- **[In KiCad's own lists](#in-kicads-own-lists).** The parts are in the symbol chooser, and a package brings
  their symbols and footprints.
- **[In a panel beside the schematic](#in-a-panel-beside-the-schematic).** It has a search, shows drawings and
  values, and places a part with one click. It also has the parts in review. It is set up faster, because it only
  needs an address.

The pictures come from a pre-release of KiCad 11 on Windows and from the example library at
`http://localhost:8765`. Yours has another address. If your KiCad speaks German, the names of the buttons are
[at the end](#the-names-in-german).

## In KiCad's own lists

### 1. Connect your computer

In PartStudio, click your name at the bottom left and open the tab **KiCad**. Click the plus sign beside
*Your computers* and enter a name for this computer.

<img src="kicad-setup/account.png" width="560" alt="The tab KiCad of the account, with the plus sign on the right">

PartStudio then shows six steps, with an address and a file for this computer. They are the same as here.

**Keep this window open until the parts are in KiCad.** You see the address and the file only this once. Both
contain a key that reads the library in your name. So do not pass them on, and connect every computer on its
own.

<img src="kicad-setup/steps.png" width="360" alt="The window “Set up KiCad on Laptop” with six steps">

### 2. Install the symbols and footprints

1. In the project window of KiCad, open the **Plugin and Content Manager**, then **Manage…**
2. Click the plus sign ❶, enter the address and confirm with **OK**. KiCad finds the name itself. Then click
   **Save** ❷.

   <img src="kicad-setup/repository.png" width="340" alt="KiCad's window “Manage Repositories”">

3. Choose the repository **PartStudio** ❶ and open the tab **Libraries** ❷. Click **Install** ❸ and then
   **Apply Pending Changes** ❹.

   <img src="kicad-setup/install.png" width="600" alt="KiCad's Plugin and Content Manager with the package PartStudio">

4. Close KiCad and open it again. Only then does it know the new library.

### 3. Add the parts

1. Download the file `PartStudio.kicad_httplib` from the window in PartStudio, and put it into a folder where it
   can stay. KiCad reads it at every start.
2. In KiCad, open **Preferences**, **Manage Symbol Libraries…**
3. Click the small arrow beside the folder button ❶, choose **HTTP (.kicad_httplib)** ❷ and then the file. The
   folder button itself does not offer this kind of file.

   <img src="kicad-setup/libraries.png" width="600" alt="KiCad's list of symbol libraries, and the menu of the small arrow">

4. Untick **Show** ❸ for `PCM_PartStudio`. KiCad needs this library, but its symbols have no part number. Now
   you are only offered complete parts.
5. Finish with **OK**.

### 4. Place a part

Open a schematic and press `A`. Search for a part number, a word of the description, or an MPN.

<img src="kicad-setup/place.png" width="560" alt="KiCad's symbol chooser with a part of PartStudio">

- **Choose the entry below PartStudio.** KiCad first selects what fits best, and that can be a part of its own
  library.
- **PartStudio can be at the top.** Click one of its categories with the right mouse button and choose
  **Pin Library**. It then has a star.
- **Leave KiCad's own library visible.** The power symbols are in it.
- **The key `D` opens the page of a placed part** in PartStudio. The page is its datasheet for KiCad.
- **No MPN gets into the schematic**, because purchasing chooses it. The part number is in the field `KPN`.

## In a panel beside the schematic

1. In the schematic editor, open **View**, **Panels**, **Remote Symbols**.

   <img src="kicad-setup/panels.png" width="480" alt="KiCad's menu View with the entry Remote Symbols">

2. Click the gear at the top of the panel.

   <img src="kicad-setup/gear.png" width="240" alt="The empty panel with the gear at the top right">

3. Enter the address of PartStudio as **Metadata URL** ❶. Click **Add / Update** ❷ and then **OK** ❸.

   <img src="kicad-setup/address.png" width="420" alt="KiCad's window “Remote Symbol Settings”">

4. Click **Sign in** in the panel. Your browser opens PartStudio. Click **Connect** there.

   <img src="kicad-setup/connect.png" width="340" alt="PartStudio asks whether to connect KiCad">

The parts then appear in the panel. It takes its colours from Windows, here the dark ones.

<img src="kicad-setup/panel.png" width="460" alt="The panel with the list of parts, and with an open part">

- **Click a part** to see its drawings, values and MPNs. Click a drawing to see it larger.
- **The plus sign puts the part at the pointer.** Click into the schematic to place it.
- **The symbol is copied into the project**, into the folder `RemoteLibrary`. The footprint is copied too if your
  package does not have it.

### Try a part before it is approved

The tab **Reviews** shows what waits for your decision, and your own work. Place such a part in an empty project
to see how it can be wired, simulated or laid out.

<img src="kicad-setup/review.png" width="460" alt="The tab Reviews of the panel, and a part in the schematic with “Not approved” below its value">

- **The part is placed as it would be after the approval.** Only the words *Not approved* are added.
- **The key `D` opens the review** in your browser. You approve or return it there.
- **Place it again** when it has changed during the review.
- **After the approval, place the part from the tab Parts.** What you have tried stays as it is, with its mark.

MPNs and PCBs are not in this tab, because there is nothing to place.

## Updates

**Parts** come by themselves. KiCad asks for changes every ten minutes, and for new categories when it starts.

**Symbols and footprints** come with a new version of the package, after every approval. KiCad then shows a red
number when it starts:

<img src="kicad-setup/new-version.png" width="230" alt="The Plugin and Content Manager with a red number">

Open the **Plugin and Content Manager**, click **Update** ❶ and then **Apply Pending Changes** ❷.

<img src="kicad-setup/update.png" width="560" alt="The package PartStudio with the button Update">

Until then, a part with a new symbol is in KiCad's list without its drawing. In the panel it is complete at
once.

## If something does not work

| What you see | What to do |
|---|---|
| `PCM_PartStudio` is not in the list of libraries. | Close KiCad and open it again. |
| A part has no drawing. | Install the update of the package. If this does not help, close KiCad and open it again. |
| KiCad does not get the parts any more. | Sign in to PartStudio with your browser. KiCad pauses when you have not done this for 30 days, or for as long as your administrator has set. |
| The panel asks you to sign in again. | Click **Sign in**. This happens after the same time, or when the panel was disconnected in PartStudio. |
| The wires do not follow when you drag a part from the panel (key `G`). | Parts that you placed in 2026 can have this fault of KiCad. Press `E` on the part and click **OK**. |
| A part is missing in the simulation. | Parts that you placed in 2026 can be excluded from it. Select them, open **Edit**, **Attributes**, and click **Exclude from Simulation** until it has no tick. |
| You have lost the address or the file. | Disconnect the computer in PartStudio and connect it again. Under **Manage…**, remove the old repository and add the new address. Put the new file in the place of the old one. |

## When you stop using a computer

In PartStudio, disconnect the computer in the tab **KiCad** of your account. This works at once, and your designs
stay as they are.

**Disconnect the panel** in the same place to end it on all your computers. For this computer alone, click the
gear in the panel and then **Sign Out**.

## The names in German

| English | German |
|---|---|
| Plugin and Content Manager | Plugin- und Content-Verwaltung |
| Manage… | Verwalten … |
| Libraries | Bibliotheken |
| Install, Update | Installieren, Aktualisieren |
| Apply Pending Changes | Ausstehende Änderungen anwenden |
| Preferences, Manage Symbol Libraries… | Einstellungen, Symbolbibliotheken verwalten … |
| Show | Zeigen |
| Pin Library | Bibliothek anheften |
| View, Panels, Remote Symbols | Ansicht, Panels, Entfernte Symbole |
| Metadata URL, Add / Update | Metadaten-URL, Hinzufügen / Aktualisieren |
| Edit, Attributes, Exclude from Simulation | Bearbeiten, Attribute, Von Simulation ausschließen |
| Save, Sign Out | Speichern, Abmelden |
