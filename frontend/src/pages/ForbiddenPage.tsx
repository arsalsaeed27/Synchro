import { Link } from 'react-router-dom';

export function ForbiddenPage() {
  return (
    <div className="panel mx-auto mt-10 max-w-md text-center">
      <h1 className="mb-2 text-2xl font-bold">403 · Not allowed</h1>
      <p className="mb-4 text-muted">Your role does not give access to this page.</p>
      <Link className="link" to="/">
        Back to the dashboard
      </Link>
    </div>
  );
}
