import { createRoot } from 'react-dom/client';
import App from './ui/App';
import './ui/style.css';

const container = document.getElementById('root');
if (!container) throw new Error('Missing application root');
createRoot(container).render(<App />);
