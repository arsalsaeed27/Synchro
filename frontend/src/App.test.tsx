import { render, screen } from '@testing-library/react';

import App from './App';

describe('App placeholder', () => {
  it('shows the SYNCHRO heading', () => {
    render(<App />);
    expect(screen.getByRole('heading', { level: 1, name: 'SYNCHRO' })).toBeInTheDocument();
  });
});
