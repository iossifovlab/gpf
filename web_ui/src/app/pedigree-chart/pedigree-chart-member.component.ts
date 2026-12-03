import { Input, Component, ChangeDetectionStrategy } from '@angular/core';
import { PedigreeData } from '../genotype-preview-model/genotype-preview';

@Component({
  // An attribute selector: the host is an SVG or a table element.
  // eslint-disable-next-line @angular-eslint/component-selector
  selector: '[gpf-pedigree-chart-member]',
  templateUrl: './pedigree-chart-member.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class PedigreeChartMemberComponent {
  @Input() public pedigreeData: PedigreeData;
}
