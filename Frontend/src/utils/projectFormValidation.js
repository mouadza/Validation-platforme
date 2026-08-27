const hasValue = (value) => String(value ?? "").trim().length > 0;

export const validateProjectForm = ({ project = {}, vehicules = [] } = {}) => {
  const errors = {};

  if (!hasValue(project.nom)) {
    errors.nom = "Le nom du projet est obligatoire.";
  }

  if (!hasValue(project.architecture)) {
    errors.architecture = "L'architecture est obligatoire.";
  }

  if (!Array.isArray(project.motorisations) || project.motorisations.length === 0) {
    errors.motorisations = "Sélectionnez au moins une motorisation.";
  }

  if (!Array.isArray(vehicules) || vehicules.length === 0) {
    errors.vehicules = "Ajoutez au moins un véhicule au projet.";
  }

  return errors;
};

export const isProjectFormValid = (values) =>
  Object.keys(validateProjectForm(values)).length === 0;
