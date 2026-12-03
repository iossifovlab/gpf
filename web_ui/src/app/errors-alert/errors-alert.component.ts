import { Component, Input, ChangeDetectionStrategy } from '@angular/core';

@Component({
  selector: 'gpf-errors-alert',
  templateUrl: './errors-alert.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class ErrorsAlertComponent {
  @Input() public errors: Array<string>;
}
