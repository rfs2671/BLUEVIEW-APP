/**
 * DATES IN PLAIN ENGLISH, WITHOUT THE BROWSER'S LANGUAGE TABLES. The first date a page writes with toLocaleDateString
 * loads them, and on a phone that alone held up the first drawing by about a tenth of a second. The app writes its dates
 * one way, so the words are here. The day is the device's own day, as before.
 */
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

/** "Dec 5" or, with the year, "Dec 5, 2025". */
export const monthDay = (d, year) => `${MONTHS[d.getMonth()].slice(0, 3)} ${d.getDate()}${year ? `, ${d.getFullYear()}` : ''}`;
/** "December 5, 2026" */
export const longDate = (d) => `${MONTHS[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}`;
/** "Wednesday" */
export const dayName = (d) => DAYS[d.getDay()];
