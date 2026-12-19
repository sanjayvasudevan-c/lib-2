jest.mock('../api.helpers', () => ({ apiPost: jest.fn(() => Promise.resolve({})) }));

import { apiPost } from '../api.helpers';
import { flushSearchMisses, noteNotHeld, noteSearchMiss } from '../searchMisses';

it('sends collected misses once, normalised and without short fragments', async () => {
  noteSearchMiss('  Quantum Gravity ');
  noteSearchMiss('quantum gravity');
  noteSearchMiss('ab');
  noteNotHeld('Kubernetes in Action');
  await flushSearchMisses();
  await flushSearchMisses();
  expect(apiPost).toHaveBeenCalledTimes(1);
  expect(apiPost).toHaveBeenCalledWith('/v1/insights/misses', { terms: ['quantum gravity'], notHeld: ['kubernetes in action'] });
});
