import {
  ButtonItem,
  DropdownItem,
  PanelSection,
  PanelSectionRow,
  ToggleField,
  staticClasses,
} from "@decky/ui";
import {
  addEventListener,
  removeEventListener,
  callable,
  definePlugin,
  toaster,
} from "@decky/api";
import { useEffect, useState } from "react";
import { FaCheck, FaKeyboard } from "react-icons/fa";

const TITLE = "Disposition clavier";

interface LayoutOption {
  spec: string;
  label: string;
}

interface Keyboard {
  id: string;
  name: string;
  bus: string;
  connected: boolean;
  layout: string;
}

interface State {
  support: "runtime" | "unsupported" | "unknown";
  gamescope_version: string;
  current: string;
  current_label: string;
  favorites: LayoutOption[];
  keyboards: Keyboard[];
  auto: boolean;
  error: string;
}

interface CatalogLayout {
  code: string;
  name: string;
  variants: { code: string; name: string }[];
}

const getState = callable<[], State>("get_state");
const getCatalog = callable<[], CatalogLayout[]>("get_catalog");
const reapply = callable<[], State>("reapply");
const setLayout = callable<[spec: string], State>("set_layout");
const assignKeyboard = callable<[id: string, spec: string], State>("assign_keyboard");
const setAuto = callable<[enabled: boolean], State>("set_auto");
const addFavorite = callable<[spec: string], State>("add_favorite");
const removeFavorite = callable<[spec: string], State>("remove_favorite");

const hint = { fontSize: "12px", opacity: 0.7, lineHeight: "16px" };

function reportError(error: unknown) {
  toaster.toast({ title: TITLE, body: String(error) });
}

function SupportNotice({ state }: { state: State }) {
  let text = "";
  if (state.error) {
    text = state.error;
  } else if (state.support === "unsupported") {
    text =
      `gamescope ${state.gamescope_version} ne sait pas changer la disposition ` +
      "à chaud : il faut la version 3.16.29 ou plus récente. Mets SteamOS à jour.";
  } else if (state.support === "unknown") {
    text =
      "Impossible d'interroger gamescope : le changement de disposition " +
      "n'a peut-être aucun effet.";
  }
  if (!text) return null;
  return (
    <PanelSectionRow>
      <div style={{ ...hint, color: "#ffc82c", opacity: 1 }}>{text}</div>
    </PanelSectionRow>
  );
}

function ManageLayouts({
  state,
  run,
}: {
  state: State;
  run: (call: Promise<State>) => void;
}) {
  const [catalog, setCatalog] = useState<CatalogLayout[]>([]);
  const [layout, setLayoutCode] = useState("");
  const [variant, setVariant] = useState("");

  useEffect(() => {
    getCatalog().then(setCatalog).catch(reportError);
  }, []);

  const variants = catalog.find((entry) => entry.code === layout)?.variants ?? [];
  const spec = layout && variant ? `${layout}:${variant}` : layout;
  const known = state.favorites.some((favorite) => favorite.spec === spec);

  return (
    <PanelSection title="Gérer les dispositions">
      <PanelSectionRow>
        <DropdownItem
          label="Langue"
          menuLabel="Langue"
          strDefaultLabel="Choisir…"
          rgOptions={catalog.map((entry) => ({
            data: entry.code,
            label: `${entry.name} — ${entry.code}`,
          }))}
          selectedOption={layout || undefined}
          onChange={(option) => {
            setLayoutCode(option.data);
            setVariant("");
          }}
        />
      </PanelSectionRow>
      {variants.length > 0 && (
        <PanelSectionRow>
          <DropdownItem
            label="Variante"
            menuLabel="Variante"
            rgOptions={[
              { data: "", label: "Standard" },
              ...variants.map((entry) => ({ data: entry.code, label: entry.name })),
            ]}
            selectedOption={variant}
            onChange={(option) => setVariant(option.data)}
          />
        </PanelSectionRow>
      )}
      <PanelSectionRow>
        <ButtonItem
          layout="below"
          disabled={!spec || known}
          onClick={() => run(addFavorite(spec))}
        >
          {known ? "Déjà dans la liste" : "Ajouter à la liste"}
        </ButtonItem>
      </PanelSectionRow>
      {state.favorites.map((favorite) => (
        <PanelSectionRow key={favorite.spec}>
          <ButtonItem
            layout="inline"
            label={favorite.label}
            onClick={() => run(removeFavorite(favorite.spec))}
          >
            Retirer
          </ButtonItem>
        </PanelSectionRow>
      ))}
    </PanelSection>
  );
}

function Content() {
  const [state, setState] = useState<State | null>(null);
  const [managing, setManaging] = useState(false);

  useEffect(() => {
    let mounted = true;
    const update = (next: State) => {
      if (mounted) setState(next);
    };
    getState().then(update).catch(reportError);
    const listener = addEventListener<[next: State]>("state_changed", update);
    return () => {
      mounted = false;
      removeEventListener("state_changed", listener);
    };
  }, []);

  const run = (call: Promise<State>) => {
    call.then(setState).catch(reportError);
  };

  if (!state) {
    return (
      <PanelSection>
        <PanelSectionRow>
          <div style={hint}>Chargement…</div>
        </PanelSectionRow>
      </PanelSection>
    );
  }

  const keyboardOptions = [
    { data: "", label: "Aucune" },
    ...state.favorites.map((favorite) => ({ data: favorite.spec, label: favorite.label })),
  ];

  return (
    <>
      <PanelSection title="Disposition active">
        <SupportNotice state={state} />
        {state.favorites.map((favorite) => (
          <PanelSectionRow key={favorite.spec}>
            <ButtonItem layout="below" onClick={() => run(setLayout(favorite.spec))}>
              <span style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: "8px" }}>
                {favorite.spec === state.current && <FaCheck />}
                {favorite.label}
              </span>
            </ButtonItem>
          </PanelSectionRow>
        ))}
        {state.current !== "" &&
          !state.favorites.some((favorite) => favorite.spec === state.current) && (
            <PanelSectionRow>
              <div style={hint}>Active : {state.current_label}</div>
            </PanelSectionRow>
          )}
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={() => run(setLayout(""))}>
            <span style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: "8px" }}>
              {state.current === "" && <FaCheck />}
              Défaut du système
            </span>
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>

      <PanelSection title="Claviers">
        {state.keyboards.length === 0 && (
          <PanelSectionRow>
            <div style={hint}>
              Aucun clavier externe détecté. Branche ou connecte un clavier pour
              lui associer une disposition.
            </div>
          </PanelSectionRow>
        )}
        {state.keyboards.map((keyboard) => (
          <PanelSectionRow key={keyboard.id}>
            <DropdownItem
              label={keyboard.name}
              description={
                keyboard.connected ? `${keyboard.bus} · connecté` : "Déconnecté"
              }
              menuLabel={keyboard.name}
              rgOptions={keyboardOptions}
              selectedOption={keyboard.layout}
              onChange={(option) => run(assignKeyboard(keyboard.id, option.data))}
            />
          </PanelSectionRow>
        ))}
        <PanelSectionRow>
          <ToggleField
            label="Changement automatique"
            description="Applique la disposition associée quand un clavier se connecte."
            checked={state.auto}
            onChange={(enabled) => run(setAuto(enabled))}
          />
        </PanelSectionRow>
      </PanelSection>

      {managing ? (
        <ManageLayouts state={state} run={run} />
      ) : (
        <PanelSection>
          <PanelSectionRow>
            <ButtonItem layout="below" onClick={() => setManaging(true)}>
              Gérer les dispositions
            </ButtonItem>
          </PanelSectionRow>
        </PanelSection>
      )}
    </>
  );
}

export default definePlugin(() => {
  // gamescope oublie la disposition à chaque redémarrage de la session : on la
  // repose dès que l'interface Steam se charge.
  // Le backend peut ne pas encore répondre à cet instant, d'où les nouveaux essais.
  const restore = (attemptsLeft: number) => {
    reapply().catch((error) => {
      if (attemptsLeft > 0) setTimeout(() => restore(attemptsLeft - 1), 5000);
      else console.error("[keyboard-layout-switcher]", error);
    });
  };
  restore(3);

  const onAutoSwitch = addEventListener<[keyboard: string, layout: string]>(
    "auto_switched",
    (keyboard, layout) => {
      toaster.toast({ title: TITLE, body: `${keyboard} → ${layout}` });
    },
  );

  return {
    name: "Keyboard Layout Switcher",
    titleView: <div className={staticClasses.Title}>{TITLE}</div>,
    content: <Content />,
    icon: <FaKeyboard />,
    onDismount() {
      removeEventListener("auto_switched", onAutoSwitch);
    },
  };
});
