// The login of the dashboard at a web address and its one account: GET and POST /api/login, POST /api/signup,
// POST /api/password and POST /api/logout (agentcake/api/login.py). Part of the /api contract of ./types.ts, which
// re-exports these types.
import type { Registration } from "./types"

/** Whether this browser has a login to the dashboard at a web address, and whether its one account (an email address
 *  and a password) is set up: the answer of GET /api/login, POST /api/login, POST /api/signup and POST /api/password
 *  (logged in), and POST /api/logout (logged out).
 *  GET /api/login: {"logged_in": true, "password_set": true, "email": "…", "reset": "…"} with a login, even while logging
 *  in is closed (email: the account's, which Settings shows); {"logged_in": false, "password_set": true, "reset": "…"}
 *  without one, reset saying how to set the password again on the server (the login page shows it under its card once
 *  "Forgot password?" is pressed); {"logged_in": false, "password_set": false, "registered": …, "email_pattern": …,
 *  "email_max_chars": …, "company_max_chars": …} while no account is set up, when the page asks for one: until this
 *  data folder has registered, in the registration card's form, with the registration's rules (Registration); 403
 *  while logging in is closed and this browser has no login; 404 on the local page (127.0.0.1), which has no login.
 *  POST /api/signup: {"logged_in": true} and the login's cookie, once; 400 an email address or a password the rules
 *  refuse, or a body without both; 409 an account is set up already (log in instead); 429 this address waits.
 *  POST /api/login: {"logged_in": true} and the login's cookie; 400 no email address or no password sent; 401 incorrect
 *  email address or password; 429 this address waits (Retry-After, in seconds); 403 logging in is closed; 503 no account
 *  is set up. POST /api/password, with a login: {"logged_in": true}, every other browser logged out; 400 an incorrect
 *  current password, a new password the rules refuse, or a body without both; 429, 403 as for a login; 401 the login has
 *  ended. POST /api/logout (body {}): {"logged_in": false}, and this browser's login ends and its cookie is emptied,
 *  whether it had a live login, an ended one or none. Any other /api request at the web address: 503 while no account
 *  is set up, else 401 without a login; the local page needs no login.
 *  Every request: 421 for another host name; 403 for a POST that the dashboard's own page did not send, or an /api
 *  GET that another site or the website's pages sent; 415 for a POST that is not JSON. Each non-2xx answer is an
 *  ApiErrorBody: show its sentence. */
export type LoginState = {
  logged_in: boolean
  password_set?: boolean
  email?: string
  reset?: string
  registered?: boolean
} & Partial<Pick<Registration, "email_pattern" | "email_max_chars" | "company_max_chars">>

/** POST /api/login body (Content-Type: application/json), from the dashboard's own page: the email address and the
 *  password as typed. */
export type LoginPayload = { email: string; password: string }

/** POST /api/signup body (Content-Type: application/json), from the dashboard's own page while no account is set up:
 *  the email address and the password as typed. */
export type SignupPayload = { email: string; password: string }

/** POST /api/password body (Content-Type: application/json), from Settings on the dashboard at a web address, with a
 *  login: the current password and the new one, as typed. */
export type PasswordPayload = { current: string; password: string }
