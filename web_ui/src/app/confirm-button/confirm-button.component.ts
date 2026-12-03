import { Component, Output, EventEmitter, Input, ChangeDetectionStrategy } from '@angular/core';

interface ConfirmCancelEvent {
  confirm?: EventEmitter<unknown>;
  cancel?: EventEmitter<unknown>;
}

@Component({
  selector: 'gpf-confirm-button',
  templateUrl: './confirm-button.component.html',
  styleUrls: ['./confirm-button.component.css'],
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class ConfirmButtonComponent {
  @Input() public hide = false;
  @Input() public message = '';
  @Input() public confirmText = 'Remove';
  @Input() public title = 'Remove';
  @Input() public iconStyle: {name: string; class: string} = {name: '', class: ''};
  @Output() public clicked = new EventEmitter(true);

  public onClick(event: unknown): void {
    this.clicked.next(event);
  }
}
