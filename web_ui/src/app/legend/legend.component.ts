import { Component, Input, ChangeDetectionStrategy } from '@angular/core';
import { LegendItem } from 'app/variant-reports/variant-reports';
import { environment } from 'environments/environment';

@Component({
  selector: 'gpf-legend',
  templateUrl: './legend.component.html',
  styleUrls: ['./legend.component.css'],
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class LegendComponent {
  @Input() public legendItems: Array<LegendItem> = [];
  public isExpanded = false;
  public imgPathPrefix = environment.imgPathPrefix;
}
