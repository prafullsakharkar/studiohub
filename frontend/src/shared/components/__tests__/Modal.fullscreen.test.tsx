import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Modal } from '@/shared/components/Modal';

afterEach(cleanup);
const full = () => screen.getByRole('dialog').hasAttribute('data-fullscreen');

describe('Modal full screen', () => {
  it('is offered only by an expandable dialog, goes both ways and keeps what was typed', () => {
    const view = render(<Modal isOpen onClose={vi.fn()} title="Plain" />);
    expect(screen.queryByRole('button', { name: 'Full screen' })).toBeNull();
    view.unmount();

    render(
      <Modal isOpen onClose={vi.fn()} title="Grid" className="max-w-5xl" expandable>
        <input aria-label="Cell" />
      </Modal>,
    );
    fireEvent.change(screen.getByLabelText('Cell'), { target: { value: 'SH010' } });
    expect(full()).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: 'Full screen' }));
    expect(full()).toBe(true);
    expect(screen.getByRole('dialog').className).not.toContain('max-w-5xl'); // the caller's width gives way
    expect((screen.getByLabelText('Cell') as HTMLInputElement).value).toBe('SH010');
    fireEvent.click(screen.getByRole('button', { name: 'Exit full screen' }));
    expect(full()).toBe(false);
  });

  it('Escape leaves full screen first and closes the dialog the second time', () => {
    const onClose = vi.fn();
    render(<Modal isOpen onClose={onClose} title="Grid" expandable />);
    fireEvent.click(screen.getByRole('button', { name: 'Full screen' }));
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(full()).toBe(false);
    expect(onClose).not.toHaveBeenCalled();
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('the close button closes it from full screen, and it opens at its normal size again', () => {
    const onClose = vi.fn();
    const at = (isOpen: boolean) => <Modal isOpen={isOpen} onClose={onClose} title="Grid" expandable />;
    const view = render(at(true));
    fireEvent.click(screen.getByRole('button', { name: 'Full screen' }));
    fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }));
    expect(onClose).toHaveBeenCalledTimes(1);
    view.rerender(at(false));
    view.rerender(at(true));
    expect(full()).toBe(false);
  });
});
