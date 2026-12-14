import { Navigate, useLocation } from "react-router";

/** A former address: opens `to` in its place, with the query and the hash it was given (the
 * Gmail callback's `/account?gmail=`, `/account#adzuna-key`). */
export function MovedTo({ to }: { to: string }) {
  const { search, hash } = useLocation();
  return <Navigate to={{ pathname: to, search, hash }} replace />;
}
