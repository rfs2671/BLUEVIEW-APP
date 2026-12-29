/** The name to save: spaces tidied; '' when there is nothing to save (empty, or the name it has). */
export const newProjectName = (typed, now) => {
  const name = String(typed || '').replace(/\s+/g, ' ').trim();
  return name && name !== String(now || '').trim() ? name : '';
};
