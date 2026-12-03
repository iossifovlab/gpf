import { Component, Input, ChangeDetectionStrategy } from '@angular/core';

@Component({
  selector: 'gpf-nothing-found-row',
  templateUrl: './nothing-found-row.component.html',
  styleUrls: ['./nothing-found-row.component.css'],
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class GpfTableNothingFoundRowComponent {
  @Input() public width: string;
}
