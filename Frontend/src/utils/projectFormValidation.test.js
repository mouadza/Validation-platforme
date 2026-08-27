import { describe, expect, it } from "vitest";
import {
  isProjectFormValid,
  validateProjectForm,
} from "./projectFormValidation";

describe("validation du formulaire projet", () => {
  it("signale tous les champs obligatoires vides", () => {
    expect(
      validateProjectForm({
        project: { nom: "   ", architecture: "", motorisations: [] },
        vehicules: [],
      })
    ).toEqual({
      nom: "Le nom du projet est obligatoire.",
      architecture: "L'architecture est obligatoire.",
      motorisations: "Sélectionnez au moins une motorisation.",
      vehicules: "Ajoutez au moins un véhicule au projet.",
    });
  });

  it("ne conserve que les erreurs des champs encore invalides", () => {
    expect(
      validateProjectForm({
        project: { nom: "Projet Atlas", architecture: 2, motorisations: [] },
        vehicules: [{ cmq: "CMQ-1", vin: "VIN-1", motorisation: 3 }],
      })
    ).toEqual({
      motorisations: "Sélectionnez au moins une motorisation.",
    });
  });

  it("accepte un projet dont tous les champs obligatoires sont renseignés", () => {
    const values = {
      project: {
        nom: "Projet Atlas",
        architecture: 2,
        motorisations: [3],
      },
      vehicules: [{ cmq: "CMQ-1", vin: "VIN-1", motorisation: 3 }],
    };

    expect(validateProjectForm(values)).toEqual({});
    expect(isProjectFormValid(values)).toBe(true);
  });
});
