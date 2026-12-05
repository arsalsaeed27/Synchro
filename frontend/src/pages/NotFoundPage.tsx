import { Link } from 'react-router-dom';

export function NotFoundPage() {
  return (
    <div className="panel mx-auto mt-10 max-w-md text-center">
      <h1 className="mb-2 text-2xl font-bold">404 · Page not found</h1>
      <p className="mb-4 text-muted">Nothing lives at this address.</p>
      <Link className="link" to="/">
        Back to the dashboard
      </Link>
    </div>
  );
}
