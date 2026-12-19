import { ApiError } from '../apiClient';
import { renewMessage } from '../loanRenewal';

it('maps server codes to student-readable text', () => {
  expect(renewMessage(new ApiError(409, 'already_renewed'))).toMatch(/already renewed/);
  expect(renewMessage(new ApiError(409, 'overdue'))).toMatch(/Overdue/);
  expect(renewMessage(new ApiError(500, 'weird'))).toMatch(/Try again/);
  expect(renewMessage(new Error('x'))).toMatch(/reach the server/);
});
