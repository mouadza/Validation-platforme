import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ProjetForm from "./ProjetForm";

vi.mock("primereact/multiselect", () => ({
  MultiSelect: ({ value = [], onChange, ...props }) => (
    <select
      {...props}
      multiple
      value={value.map(String)}
      onChange={(event) =>
        onChange({
          value: Array.from(event.target.selectedOptions, (option) => Number(option.value)),
        })
      }
    />
  ),
}));

vi.mock("../api/index", () => ({
  vehiculesAPI: { check: vi.fn() },
}));

const baseProps = {
  title: "Créer un projet",
  submitLabel: "Créer Projet",
  setProject: vi.fn(),
  users: [],
  architectures: [{ id: 1, nom: "Architecture A" }],
  motorisations: [{ id: 2, nom: "Électrique" }],
  affectations: { PPL: [], VALIDEUR: [], VISITEUR: [] },
  setAffectations: vi.fn(),
  setVehicules: vi.fn(),
};

describe("ProjetForm", () => {
  let container;
  let root;

  beforeEach(() => {
    globalThis.IS_REACT_ACT_ENVIRONMENT = true;
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(() => {
    act(() => root.unmount());
    container.remove();
    vi.clearAllMocks();
  });

  const clickSubmit = () => {
    const button = Array.from(container.querySelectorAll("button")).find(
      (item) => item.textContent.includes("Créer Projet")
    );
    act(() => button.click());
  };

  it("bloque l'envoi et affiche les erreurs des champs obligatoires", () => {
    const onSubmit = vi.fn();

    act(() => {
      root.render(
        <ProjetForm
          {...baseProps}
          project={{ nom: "", architecture: "", motorisations: [] }}
          vehicules={[]}
          onSubmit={onSubmit}
        />
      );
    });

    clickSubmit();

    expect(onSubmit).not.toHaveBeenCalled();
    expect(container.textContent).toContain("Le nom du projet est obligatoire.");
    expect(container.textContent).toContain("L'architecture est obligatoire.");
    expect(container.textContent).toContain("Sélectionnez au moins une motorisation.");
    expect(container.textContent).toContain("Ajoutez au moins un véhicule au projet.");
  });

  it("déclenche l'envoi lorsque tous les champs obligatoires sont renseignés", () => {
    const onSubmit = vi.fn();

    act(() => {
      root.render(
        <ProjetForm
          {...baseProps}
          project={{ nom: "Projet Atlas", architecture: 1, motorisations: [2] }}
          vehicules={[{ cmq: "CMQ-1", vin: "VIN-1", motorisation: 2 }]}
          onSubmit={onSubmit}
        />
      );
    });

    clickSubmit();

    expect(onSubmit).toHaveBeenCalledOnce();
  });
});
